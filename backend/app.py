import sys
import os

# Ensure project directories are in python search path
CURRENT_DIR = os.path.abspath(os.path.dirname(__file__))
if os.path.basename(CURRENT_DIR).lower() == 'backend':
    PROJECT_ROOT = os.path.dirname(CURRENT_DIR)
else:
    PROJECT_ROOT = CURRENT_DIR

BACKEND_DIR = os.path.join(PROJECT_ROOT, 'backend')
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)
if os.path.isdir(BACKEND_DIR) and BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import py_loader
import math
import time
import re
from datetime import datetime, timezone
from functools import wraps
from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, jsonify, g, abort
)
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from config import Config
from models import (
    db, User, Project, CommunityPost, PostComment,
    SavedCalculation, FeedbackMessage, EnergyTip, EducationalArticle
)


def _ensure_saved_calculation_columns():
    """Add new multi-source columns to existing saved_calculations tables if missing."""
    inspector = inspect(db.engine)
    if 'saved_calculations' not in inspector.get_table_names():
        return
    existing_cols = {col['name'] for col in inspector.get_columns('saved_calculations')}
    migrations = []
    if 'energy_source' not in existing_cols:
        migrations.append("ALTER TABLE saved_calculations ADD COLUMN energy_source VARCHAR(30) DEFAULT 'Solar'")
    if 'source_details' not in existing_cols:
        migrations.append("ALTER TABLE saved_calculations ADD COLUMN source_details VARCHAR(255) NULL")
    for stmt in migrations:
        db.session.execute(text(stmt))
    if migrations:
        db.session.commit()


def _build_projection_25yr(annual_kwh, tariff_rate, annual_savings):
    """Build 25-year cumulative savings projection with 3% annual utility escalation."""
    projection = []
    curr_savings_accum = 0.0
    curr_nosolar_accum = 0.0
    rate_factor = 1.0
    for yr in range(1, 26):
        rate_factor *= 1.03
        curr_nosolar_accum += (annual_kwh * tariff_rate * rate_factor)
        curr_savings_accum += (annual_savings * rate_factor)
        if yr in (1, 5, 10, 15, 20, 25):
            projection.append({
                'year': yr,
                'cumulative_savings': round(curr_savings_accum, 0),
                'cost_without_solar': round(curr_nosolar_accum, 0)
            })
    return projection


def _calculate_source_metrics(
    source_key, label, recommended_kw, annual_generation_kwh,
    monthly_bill, annual_kwh, tariff_rate,
    cost_per_watt, incentive_rate, co2_kg_per_kwh,
    capacity_factor_pct, unit_summary, feasible, feasibility_message,
    extra_fields=None
):
    """Compute unified financial, environmental, and 25-year metrics for any energy source in INR."""
    monthly_generation_kwh = round(annual_generation_kwh / 12.0, 1)
    monthly_value = monthly_generation_kwh * tariff_rate
    min_grid_fee = min(150.0, max(50.0, round(monthly_bill * 0.05, 2)))
    new_monthly_bill = max(min_grid_fee, round(monthly_bill - monthly_value, 2))
    monthly_savings = max(0.0, round(monthly_bill - new_monthly_bill, 2))
    annual_savings = round(monthly_savings * 12.0, 2)

    gross_cost = recommended_kw * 1000.0 * cost_per_watt
    if extra_fields and extra_fields.get('solar_subsidy') is not None:
        subsidy_amount = round(float(extra_fields['solar_subsidy']), 0)
    else:
        subsidy_amount = round(gross_cost * incentive_rate, 0)
    net_system_cost = max(100.0, round(gross_cost - subsidy_amount, 0))
    payback_years = round(net_system_cost / annual_savings, 1) if annual_savings > 0 else 0.0

    # Levelized Cost of Energy (LCOE) per unit / kWh over 25 years
    lifetime_generation_kwh = round(annual_generation_kwh * 25.0, 1)
    lcoe_per_kwh = round(net_system_cost / max(1.0, lifetime_generation_kwh), 2)
    unit_cost_savings_pct = round(max(0.0, ((tariff_rate - lcoe_per_kwh) / max(0.01, tariff_rate)) * 100.0), 1)
    lifetime_savings = round(annual_savings * 25.0, 2)
    lifetime_net_profit = round(lifetime_savings - net_system_cost, 2)
    roi_pct = round((lifetime_net_profit / max(1.0, net_system_cost)) * 100.0, 1)

    daily_generation_kwh = round(annual_generation_kwh / 365.0, 1)
    monthly_usage_kwh = annual_kwh / 12.0
    coverage_pct = round((annual_generation_kwh / max(1.0, annual_kwh)) * 100.0, 1)
    monthly_lcoe_cost = round(monthly_generation_kwh * lcoe_per_kwh, 2)
    monthly_usage_balance_kwh = round(monthly_generation_kwh - monthly_usage_kwh, 1)

    annual_co2_saved_tons = round(annual_generation_kwh * (co2_kg_per_kwh / 1000.0), 2)
    trees_equivalent = int(round(annual_co2_saved_tons * 1000.0 / 21.77))
    car_miles_avoided = int(round(annual_co2_saved_tons * 2480.0))

    result = {
        'source': source_key,
        'label': label,
        'recommended_kw': recommended_kw,
        'capacity_factor_pct': capacity_factor_pct,
        'unit_summary': unit_summary,
        'feasible': feasible,
        'feasibility_message': feasibility_message,
        'daily_generation': daily_generation_kwh,
        'monthly_generation': monthly_generation_kwh,
        'annual_generation': round(annual_generation_kwh, 1),
        'lifetime_generation': lifetime_generation_kwh,
        'coverage_pct': coverage_pct,
        'new_monthly_bill': new_monthly_bill,
        'monthly_savings': monthly_savings,
        'annual_savings': annual_savings,
        'monthly_solar_value': round(monthly_value, 2),
        'monthly_lcoe_cost': monthly_lcoe_cost,
        'monthly_usage_balance_kwh': monthly_usage_balance_kwh,
        'gross_cost': round(gross_cost, 0),
        'subsidy_amount': subsidy_amount,
        'net_system_cost': net_system_cost,
        'payback_years': payback_years,
        'lcoe_per_kwh': lcoe_per_kwh,
        'unit_cost_savings_pct': unit_cost_savings_pct,
        'lifetime_savings': lifetime_savings,
        'lifetime_net_profit': lifetime_net_profit,
        'roi_pct': roi_pct,
        'annual_co2_saved_tons': annual_co2_saved_tons,
        'trees_equivalent': trees_equivalent,
        'car_miles_avoided': car_miles_avoided,
        'projection_25yr': _build_projection_25yr(annual_kwh, tariff_rate, annual_savings),
    }
    if extra_fields:
        result.update(extra_fields)
    return result


def compute_all_energy_sources(data):
    """Calculate renewable energy sizing and savings across Solar, Wind, Hydro, and Biomass in INR."""
    # Monthly bill in INR: defaults to ₹3,000, accepts custom input
    monthly_bill = max(100.0, float(data.get('monthly_bill', 3000.0)))
    # Tariff rate in INR/kWh: defaults to ₹7.50 / kWh
    tariff_rate = max(1.0, min(100.0, float(data.get('tariff_rate', 7.50))))
    offset_pct = max(0.2, min(2.0, float(data.get('offset_percentage', 100.0)) / 100.0))

    # Source-specific parameters with sensible defaults
    sunlight_hours = max(2.5, min(8.0, float(data.get('sunlight_hours', 5.0))))
    roof_area = max(50.0, float(data.get('roof_area', 500.0)))
    panel_wattage = max(250, min(700, int(data.get('panel_wattage', 400))))

    wind_speed = max(3.0, min(15.0, float(data.get('wind_speed', 6.0))))
    rotor_diameter = max(2.0, min(30.0, float(data.get('rotor_diameter', 6.0))))

    water_flow = max(5.0, min(1000.0, float(data.get('water_flow', 45.0))))  # L/s
    hydro_head = max(2.0, min(150.0, float(data.get('hydro_head', 12.0))))  # meters

    daily_feedstock = max(5.0, min(2000.0, float(data.get('daily_feedstock', 50.0))))  # kg/day
    feedstock_type = str(data.get('feedstock_type', 'agricultural')).strip().lower()
    feedstock_yields = {
        'agricultural': ('Crop & Agri Residue', 0.42),
        'manure': ('Livestock Manure', 0.30),
        'food_waste': ('Food & Organic Waste', 0.50),
    }
    feedstock_label, biogas_m3_per_kg = feedstock_yields.get(
        feedstock_type, feedstock_yields['agricultural']
    )

    monthly_kwh = monthly_bill / tariff_rate
    annual_kwh = monthly_kwh * 12.0
    daily_kwh = monthly_kwh / 30.0
    target_annual_kwh = annual_kwh * offset_pct

    # Indian benchmark installation costs in INR (₹/Watt)
    solar_cost_per_watt = 55.0   # ₹55/W rooftop solar benchmark in India
    wind_cost_per_watt = 65.0    # ₹65/W
    hydro_cost_per_watt = 75.0   # ₹75/W
    biomass_cost_per_watt = 80.0 # ₹80/W

    # 1. Solar Photovoltaic for House (calculated from actual panels built per house)
    solar_pr = 0.78
    target_solar_kw = max(0.5, round(target_annual_kwh / (sunlight_hours * 365.0 * solar_pr), 2))
    panels_count = max(1, int(round((target_solar_kw * 1000.0) / panel_wattage)))
    actual_built_kw = round((panels_count * panel_wattage) / 1000.0, 2)

    solar_annual_gen = round(actual_built_kw * sunlight_hours * 365.0 * solar_pr, 1)
    solar_monthly_gen = round(solar_annual_gen / 12.0, 1)
    solar_daily_gen = round(solar_annual_gen / 365.0, 1)
    solar_lifetime_gen = round(solar_annual_gen * 25.0, 1)

    required_roof_area = round(actual_built_kw * 75.0, 1)
    solar_feasible = roof_area >= required_roof_area
    solar_cf = round((sunlight_hours * solar_pr / 24.0) * 100.0, 1)

    # Solar cost and Indian PM Surya Ghar Muft Bijli Yojana subsidy
    gross_solar_cost = round(actual_built_kw * 1000.0 * solar_cost_per_watt, 0)
    if actual_built_kw <= 1.2:
        solar_subsidy = round(min(gross_solar_cost * 0.6, 30000.0), 0)
    elif actual_built_kw <= 2.2:
        solar_subsidy = round(min(gross_solar_cost * 0.5, 60000.0), 0)
    else:
        solar_subsidy = round(min(gross_solar_cost * 0.4, 78000.0), 0)

    net_solar_cost = max(100.0, gross_solar_cost - solar_subsidy)
    solar_lcoe = round(net_solar_cost / max(1.0, solar_lifetime_gen), 2)
    solar_unit_savings_pct = round(max(0.0, ((tariff_rate - solar_lcoe) / max(0.01, tariff_rate)) * 100.0), 1)
    monthly_solar_lcoe_cost = round(solar_monthly_gen * solar_lcoe, 2)
    cost_for_current_usage_with_solar = round(monthly_kwh * solar_lcoe, 2)

    solar = _calculate_source_metrics(
        source_key='solar',
        label='Solar Energy',
        recommended_kw=actual_built_kw,
        annual_generation_kwh=solar_annual_gen,
        monthly_bill=monthly_bill,
        annual_kwh=annual_kwh,
        tariff_rate=tariff_rate,
        cost_per_watt=solar_cost_per_watt,
        incentive_rate=round(solar_subsidy / max(1.0, gross_solar_cost), 4),
        co2_kg_per_kwh=0.820,
        capacity_factor_pct=solar_cf,
        unit_summary=f"{panels_count} Panels ({panel_wattage}W) • {actual_built_kw} kW",
        feasible=solar_feasible,
        feasibility_message=(
            f"Roof space is adequate (Needs ~{required_roof_area} sq.ft, Available: {int(round(roof_area))} sq.ft)"
            if solar_feasible else
            f"Space tight: Needs ~{required_roof_area} sq.ft (Available: {int(round(roof_area))} sq.ft)"
        ),
        extra_fields={
            'panels_count': panels_count,
            'panel_wattage': panel_wattage,
            'target_solar_kw': target_solar_kw,
            'actual_built_kw': actual_built_kw,
            'required_roof_area': required_roof_area,
            'roof_adequate': solar_feasible,
            'daily_solar_generation': solar_daily_gen,
            'monthly_solar_generation': solar_monthly_gen,
            'annual_solar_generation': solar_annual_gen,
            'lifetime_solar_generation': solar_lifetime_gen,
            'solar_coverage_pct': round((solar_annual_gen / max(1.0, annual_kwh)) * 100.0, 1),
            'solar_lcoe_per_kwh': solar_lcoe,
            'solar_cost_per_unit_savings_pct': solar_unit_savings_pct,
            'monthly_solar_lcoe_cost': monthly_solar_lcoe_cost,
            'cost_for_current_usage_with_solar': cost_for_current_usage_with_solar,
            'solar_subsidy': solar_subsidy,
            'gross_solar_cost': gross_solar_cost,
            'net_solar_cost': net_solar_cost,
        }
    )

    # 2. Wind Energy
    wind_cf = min(0.48, max(0.12, 0.055 * (wind_speed - 1.5)))
    wind_kw = max(0.5, round(target_annual_kwh / (8760.0 * wind_cf), 2))
    wind_annual_gen = round(wind_kw * 8760.0 * wind_cf, 1)
    swept_area = math.pi * ((rotor_diameter / 2.0) ** 2)
    single_turbine_avg_kw = (0.5 * 1.225 * swept_area * (wind_speed ** 3) * 1.91 * 0.34) / 1000.0
    single_turbine_annual_kwh = single_turbine_avg_kw * 8760.0
    turbines_needed = max(1, int(math.ceil(target_annual_kwh / max(100.0, single_turbine_annual_kwh))))
    wind_feasible = (wind_speed >= 4.5 and turbines_needed <= 2)
    wind = _calculate_source_metrics(
        source_key='wind',
        label='Wind Energy',
        recommended_kw=wind_kw,
        annual_generation_kwh=wind_annual_gen,
        monthly_bill=monthly_bill,
        annual_kwh=annual_kwh,
        tariff_rate=tariff_rate,
        cost_per_watt=wind_cost_per_watt,
        incentive_rate=0.30,
        co2_kg_per_kwh=0.820,
        capacity_factor_pct=round(wind_cf * 100.0, 1),
        unit_summary=f"{turbines_needed} Turbine(s) ({rotor_diameter:.1f}m Rotor)",
        feasible=wind_feasible,
        feasibility_message=(
            f"Good wind resource ({wind_speed:.1f} m/s): {turbines_needed} turbine(s) with {rotor_diameter:.1f}m rotor meets target"
            if wind_feasible else
            f"Low wind ({wind_speed:.1f} m/s) or larger rotor needed ({turbines_needed} units required)"
        ),
        extra_fields={
            'wind_speed': wind_speed,
            'rotor_diameter': rotor_diameter,
            'turbines_needed': turbines_needed,
            'single_turbine_annual_kwh': round(single_turbine_annual_kwh, 0),
        }
    )

    # 3. Hydro Electric Power Energy (Micro-Hydro Run-of-River)
    hydro_cf = 0.75
    hydro_kw = max(0.3, round(target_annual_kwh / (8760.0 * hydro_cf), 2))
    hydro_annual_gen = round(hydro_kw * 8760.0 * hydro_cf, 1)
    site_hydro_kw = round(9.81 * (water_flow / 1000.0) * hydro_head * 0.65, 2)
    site_hydro_annual_kwh = round(site_hydro_kw * 8760.0 * hydro_cf, 1)
    hydro_feasible = site_hydro_kw >= hydro_kw
    hydro = _calculate_source_metrics(
        source_key='hydro',
        label='Hydro Electric',
        recommended_kw=hydro_kw,
        annual_generation_kwh=hydro_annual_gen,
        monthly_bill=monthly_bill,
        annual_kwh=annual_kwh,
        tariff_rate=tariff_rate,
        cost_per_watt=hydro_cost_per_watt,
        incentive_rate=0.30,
        co2_kg_per_kwh=0.820,
        capacity_factor_pct=round(hydro_cf * 100.0, 1),
        unit_summary=f"{site_hydro_kw} kW Stream Potential",
        feasible=hydro_feasible,
        feasibility_message=(
            f"Stream potential ({site_hydro_kw} kW) exceeds {hydro_kw} kW requirement (24/7 baseload)"
            if hydro_feasible else
            f"Stream potential ({site_hydro_kw} kW) is below {hydro_kw} kW needed; increase flow or head"
        ),
        extra_fields={
            'water_flow': water_flow,
            'hydro_head': hydro_head,
            'site_hydro_kw': site_hydro_kw,
            'site_hydro_annual_kwh': site_hydro_annual_kwh,
        }
    )

    # 4. Biomass / Biogas Energy
    biomass_cf = 0.75
    biomass_kw = max(0.5, round(target_annual_kwh / (8760.0 * biomass_cf), 2))
    biomass_annual_gen = round(biomass_kw * 8760.0 * biomass_cf, 1)
    daily_biogas_m3 = round(daily_feedstock * biogas_m3_per_kg, 1)
    daily_potential_kwh = round(daily_biogas_m3 * 1.92, 1)
    annual_potential_kwh = round(daily_potential_kwh * 365.0, 1)
    biomass_feasible = annual_potential_kwh >= target_annual_kwh
    biomass = _calculate_source_metrics(
        source_key='biomass',
        label='Biomass / Biogas',
        recommended_kw=biomass_kw,
        annual_generation_kwh=biomass_annual_gen,
        monthly_bill=monthly_bill,
        annual_kwh=annual_kwh,
        tariff_rate=tariff_rate,
        cost_per_watt=biomass_cost_per_watt,
        incentive_rate=0.30,
        co2_kg_per_kwh=0.720,
        capacity_factor_pct=round(biomass_cf * 100.0, 1),
        unit_summary=f"{int(round(daily_feedstock))} kg/day ({daily_potential_kwh} kWh/d)",
        feasible=biomass_feasible,
        feasibility_message=(
            f"Feedstock ({int(round(daily_feedstock))} kg/day {feedstock_label}) supplies {annual_potential_kwh:,.0f} kWh/yr"
            if biomass_feasible else
            f"Feedstock produces {annual_potential_kwh:,.0f} kWh/yr vs {target_annual_kwh:,.0f} kWh/yr target"
        ),
        extra_fields={
            'daily_feedstock': daily_feedstock,
            'feedstock_type': feedstock_type,
            'feedstock_label': feedstock_label,
            'daily_biogas_m3': daily_biogas_m3,
            'daily_potential_kwh': daily_potential_kwh,
            'annual_potential_kwh': annual_potential_kwh,
        }
    )

    return {
        'currency_symbol': '₹',
        'currency_code': 'INR',
        'monthly_bill': round(monthly_bill, 2),
        'tariff_rate': tariff_rate,
        'monthly_kwh': round(monthly_kwh, 1),
        'daily_kwh': round(daily_kwh, 1),
        'annual_kwh': round(annual_kwh, 1),
        'offset_percentage': round(offset_pct * 100.0, 0),
        'sources': {
            'solar': solar,
            'wind': wind,
            'hydro': hydro,
            'biomass': biomass,
        }
    }


def calculate_bescom_comparison(params):
    """
    Detailed Per-House Solar Power vs. BESCOM Power Comparison & Awareness Model.
    Models Karnataka KERC Domestic LT-2a Tariff Structure and PM Surya Ghar Solar Subsidies.
    """
    house_no = str(params.get('house_no', '#42, Indiranagar')).strip() or '#42, Indiranagar'
    bescom_id = str(params.get('bescom_id', 'W2-108492')).strip() or 'W2-108492'
    consumer_name = str(params.get('consumer_name', 'Resident Consumer')).strip() or 'Resident Consumer'
    sub_division = str(params.get('sub_division', 'Indiranagar Sub-Division, Bengaluru')).strip() or 'Indiranagar Sub-Division, Bengaluru'

    try:
        sanctioned_load_kw = max(1.0, float(params.get('sanctioned_load_kw', 3.0)))
    except (ValueError, TypeError):
        sanctioned_load_kw = 3.0

    try:
        monthly_kwh = float(params.get('monthly_kwh', 0))
    except (ValueError, TypeError):
        monthly_kwh = 0.0

    try:
        monthly_bill = float(params.get('monthly_bill', 0))
    except (ValueError, TypeError):
        monthly_bill = 0.0

    try:
        roof_area = max(50.0, float(params.get('roof_area', 400.0)))
    except (ValueError, TypeError):
        roof_area = 400.0

    try:
        sunlight_hours = max(3.0, min(7.0, float(params.get('sunlight_hours', 4.8))))
    except (ValueError, TypeError):
        sunlight_hours = 4.8

    # 1. BESCOM LT-2a Domestic Tariff Breakdown (Karnataka KERC)
    # Fixed charge: ₹110 for 1st kW + ₹210 for each additional kW
    fixed_charge = 110.0 + max(0.0, sanctioned_load_kw - 1.0) * 210.0

    # If monthly_kwh is 0, estimate from bill; if bill is 0, calculate from kwh
    if monthly_kwh <= 0 and monthly_bill > 0:
        monthly_kwh = max(50.0, round(monthly_bill / 7.50, 1))
    elif monthly_kwh <= 0 and monthly_bill <= 0:
        monthly_kwh = 350.0  # Standard residential baseline

    # Energy charge in Karnataka LT-2a: ~₹5.90/kWh average
    energy_charge = monthly_kwh * 5.90
    # FPPCA (Fuel adjustment surcharge): ~₹0.50/kWh
    fppca_charge = monthly_kwh * 0.50
    # Karnataka Electricity Tax (9% on energy + FPPCA)
    tax_charge = (energy_charge + fppca_charge) * 0.09
    calculated_bescom_bill = round(fixed_charge + energy_charge + fppca_charge + tax_charge, 2)

    if monthly_bill <= 0:
        monthly_bill = calculated_bescom_bill

    annual_bescom_bill = round(monthly_bill * 12.0, 2)
    effective_bescom_tariff = round(monthly_bill / max(1.0, monthly_kwh), 2)
    annual_kwh = round(monthly_kwh * 12.0, 1)

    # 2. Rooftop Solar Photovoltaic Sizing (Per House)
    solar_pr = 0.78
    req_kw = round(annual_kwh / (sunlight_hours * 365.0 * solar_pr), 2)
    solar_kw = max(1.0, round(req_kw * 2.0) / 2.0)

    panel_wattage = 400
    panels_count = max(2, int(round((solar_kw * 1000.0) / panel_wattage)))
    actual_built_kw = round((panels_count * panel_wattage) / 1000.0, 2)

    annual_solar_gen = round(actual_built_kw * sunlight_hours * 365.0 * solar_pr, 1)
    monthly_solar_gen = round(annual_solar_gen / 12.0, 1)
    daily_solar_gen = round(annual_solar_gen / 365.0, 1)
    lifetime_solar_gen = round(annual_solar_gen * 25.0, 1)

    # Roof feasibility
    req_roof_area = round(actual_built_kw * 75.0, 1)
    roof_feasible = roof_area >= req_roof_area

    # Costs and PM Surya Ghar Subsidy
    cost_per_watt = 55.0  # ₹55/W benchmark in India
    gross_solar_cost = round(actual_built_kw * 1000.0 * cost_per_watt, 0)

    if actual_built_kw <= 1.2:
        subsidy = min(gross_solar_cost * 0.6, 30000.0)
    elif actual_built_kw <= 2.2:
        subsidy = min(gross_solar_cost * 0.5, 60000.0)
    else:
        subsidy = min(gross_solar_cost * 0.4, 78000.0)

    net_solar_cost = max(100.0, gross_solar_cost - subsidy)
    solar_lcoe = round(net_solar_cost / max(1.0, lifetime_solar_gen), 2)

    # Solar Outflow with Net Metering: nominal grid fixed / meter charge
    solar_monthly_bill = 150.0
    monthly_savings = max(0.0, round(monthly_bill - solar_monthly_bill, 2))
    annual_savings = round(monthly_savings * 12.0, 2)
    payback_years = round(net_solar_cost / max(1.0, annual_savings), 2)

    # 10-Year and 25-Year Projections (BESCOM escalating at 4.5% annually vs Solar fixed capital)
    bescom_10yr = 0.0
    solar_10yr = net_solar_cost
    b_rate = 1.0
    for y in range(1, 11):
        b_rate *= 1.045
        bescom_10yr += (annual_bescom_bill * b_rate)
        solar_10yr += (solar_monthly_bill * 12.0)

    b_rate = 1.0
    chart_years = []
    chart_bescom_cum = []
    chart_solar_cum = []
    chart_savings_cum = []

    running_b = 0.0
    running_s = net_solar_cost

    for y in range(1, 26):
        b_rate *= 1.045
        running_b += (annual_bescom_bill * b_rate)
        running_s += (solar_monthly_bill * 12.0)
        if y == 12:
            running_s += 25000.0  # Inverter refresh reserve at Year 12
        if y in (1, 3, 5, 10, 15, 20, 25):
            chart_years.append(f"Year {y}")
            chart_bescom_cum.append(round(running_b, 0))
            chart_solar_cum.append(round(running_s, 0))
            chart_savings_cum.append(round(running_b - running_s, 0))

    bescom_25yr = round(running_b, 0)
    solar_25yr = round(running_s, 0)
    net_lifetime_savings = round(bescom_25yr - solar_25yr, 0)
    roi_pct = round((net_lifetime_savings / max(1.0, net_solar_cost)) * 100.0, 0)

    # Environmental & Resource Comparison per House
    # Karnataka grid carbon factor: 0.820 kg CO2 / kWh
    bescom_co2_annual_tons = round((annual_kwh * 0.820) / 1000.0, 2)
    solar_co2_saved_annual_tons = round((annual_solar_gen * 0.820) / 1000.0, 2)
    lifetime_co2_saved_tons = round(solar_co2_saved_annual_tons * 25.0, 1)
    trees_equivalent = int(round((annual_solar_gen * 0.820) / 21.77))
    coal_burned_annual_kg = round(annual_kwh * 0.45, 1)
    coal_saved_annual_kg = round(annual_solar_gen * 0.45, 1)
    td_loss_kwh = round(annual_solar_gen * 0.125, 1)  # 12.5% T&D loss avoided

    # Comparison Table Rows
    comparison_table = [
        {
            'metric': 'Primary Energy Source',
            'bescom': 'Thermal Grid Mix (~65% Coal - RTPS/BTPS, Gas & Central Pool)',
            'solar': '100% Pure Sunlight (Photovoltaic Solar PV)',
            'impact': 'Zero fossil fuel burning; infinite natural renewable resource',
            'advantage': 'solar'
        },
        {
            'metric': 'Effective Unit Cost (₹/kWh)',
            'bescom': f"₹{effective_bescom_tariff:.2f}/kWh (Incl. Fixed, FPPCA & 9% Tax)",
            'solar': f"₹{solar_lcoe:.2f}/kWh (Levelized LCOE over 25 Years)",
            'impact': f"Solar electricity is ~{round((1.0 - solar_lcoe/max(0.1, effective_bescom_tariff))*100)}% cheaper per unit",
            'advantage': 'solar'
        },
        {
            'metric': 'Average Monthly Household Bill',
            'bescom': f"₹{monthly_bill:,.0f}/month",
            'solar': f"₹{solar_monthly_bill:,.0f}/month (Net-metering grid fee)",
            'impact': f"Monthly cash savings of ₹{monthly_savings:,.0f}/mo for this house",
            'advantage': 'solar'
        },
        {
            'metric': 'Annual Electricity Outflow',
            'bescom': f"₹{annual_bescom_bill:,.0f}/year",
            'solar': f"₹{(solar_monthly_bill * 12):,.0f}/year",
            'impact': f"Guaranteed annual household savings of ₹{annual_savings:,.0f}/yr",
            'advantage': 'solar'
        },
        {
            'metric': '10-Year Cumulative Cost',
            'bescom': f"₹{bescom_10yr:,.0f} (Factoring 4.5% annual tariff hikes)",
            'solar': f"₹{solar_10yr:,.0f} (Net capital + grid connection)",
            'impact': f"10-Year net household dividend of ₹{(bescom_10yr - solar_10yr):,.0f}",
            'advantage': 'solar'
        },
        {
            'metric': '25-Year Lifetime Expenditure',
            'bescom': f"₹{bescom_25yr:,.0f} (Ongoing recurring expense)",
            'solar': f"₹{solar_25yr:,.0f} (Includes inverter replacement reserve)",
            'impact': f"Total lifetime wealth saved: ₹{net_lifetime_savings:,.0f} (ROI: {roi_pct:,.0f}%)",
            'advantage': 'solar'
        },
        {
            'metric': 'Government Capital Subsidy',
            'bescom': '₹0 (Zero subsidy on monthly grid utility consumption)',
            'solar': f"₹{subsidy:,.0f} (PM Surya Ghar Muft Bijli Yojana DBT)",
            'impact': f"Government directly funds ~{round((subsidy/gross_solar_cost)*100)}% of system installation",
            'advantage': 'solar'
        },
        {
            'metric': 'Payback Period',
            'bescom': 'Never (Perpetual lifetime liability)',
            'solar': f"{payback_years} Years (Rapid recovery of net investment)",
            'impact': f"Free electricity for remaining ~{round(25.0 - payback_years, 1)} years of panel lifespan",
            'advantage': 'solar'
        },
        {
            'metric': 'Transmission & Distribution (T&D) Loss',
            'bescom': '11.5% - 13.5% line loss over high-voltage distribution lines',
            'solar': '0% Transmission Loss (Generated directly on rooftop)',
            'impact': f"Avoids wasting ~{td_loss_kwh:,.0f} kWh/year across the distribution feeder",
            'advantage': 'solar'
        },
        {
            'metric': 'Annual Carbon Footprint (CO₂)',
            'bescom': f"{bescom_co2_annual_tons} Metric Tons CO₂/year emitted",
            'solar': '0.00 Metric Tons direct emissions (100% Clean)',
            'impact': f"Eliminates {solar_co2_saved_annual_tons} Tons CO₂/year (~{trees_equivalent} trees equiv)",
            'advantage': 'solar'
        },
        {
            'metric': 'Raw Thermal Coal Consumed',
            'bescom': f"~{coal_burned_annual_kg:,.0f} kg coal burned per year for this house",
            'solar': '0 kg Coal Burned (Clean photon energy)',
            'impact': f"Saves ~{coal_saved_annual_kg:,.0f} kg of non-renewable fossil fuel every year",
            'advantage': 'solar'
        },
        {
            'metric': 'Grid Peak Shaving & Transformer Health',
            'bescom': 'Peak daytime AC load strains 11kV distribution transformers',
            'solar': f"Supplies {actual_built_kw} kW peak power during 11 AM - 3 PM sunshine",
            'impact': 'Prevents local DTC transformer overheating and voltage sag in neighborhood',
            'advantage': 'solar'
        }
    ]

    return {
        'currency_symbol': '₹',
        'currency_code': 'INR',
        'house_no': house_no,
        'bescom_id': bescom_id,
        'consumer_name': consumer_name,
        'sub_division': sub_division,
        'sanctioned_load_kw': sanctioned_load_kw,
        'monthly_kwh': monthly_kwh,
        'monthly_bill': monthly_bill,
        'annual_kwh': annual_kwh,
        'effective_bescom_tariff': effective_bescom_tariff,
        'fixed_charge': round(fixed_charge, 2),
        'energy_charge': round(energy_charge, 2),
        'fppca_charge': round(fppca_charge, 2),
        'tax_charge': round(tax_charge, 2),
        'annual_bescom_bill': annual_bescom_bill,
        'bescom_10yr': round(bescom_10yr, 0),
        'bescom_25yr': bescom_25yr,
        # Solar metrics
        'solar_kw': actual_built_kw,
        'panels_count': panels_count,
        'panel_wattage': panel_wattage,
        'req_roof_area': req_roof_area,
        'roof_area': roof_area,
        'roof_feasible': roof_feasible,
        'monthly_solar_gen': monthly_solar_gen,
        'annual_solar_gen': annual_solar_gen,
        'daily_solar_gen': daily_solar_gen,
        'lifetime_solar_gen': lifetime_solar_gen,
        'gross_solar_cost': gross_solar_cost,
        'subsidy': subsidy,
        'net_solar_cost': net_solar_cost,
        'solar_lcoe': solar_lcoe,
        'solar_monthly_bill': solar_monthly_bill,
        'monthly_savings': monthly_savings,
        'annual_savings': annual_savings,
        'payback_years': payback_years,
        'solar_10yr': round(solar_10yr, 0),
        'solar_25yr': solar_25yr,
        'net_lifetime_savings': net_lifetime_savings,
        'roi_pct': roi_pct,
        # Environmental
        'bescom_co2_annual_tons': bescom_co2_annual_tons,
        'solar_co2_saved_annual_tons': solar_co2_saved_annual_tons,
        'lifetime_co2_saved_tons': lifetime_co2_saved_tons,
        'trees_equivalent': trees_equivalent,
        'coal_burned_annual_kg': coal_burned_annual_kg,
        'coal_saved_annual_kg': coal_saved_annual_kg,
        'td_loss_kwh': td_loss_kwh,
        # Chart Data
        'chart_years': chart_years,
        'chart_bescom_cum': chart_bescom_cum,
        'chart_solar_cum': chart_solar_cum,
        'chart_savings_cum': chart_savings_cum,
        # Table
        'comparison_table': comparison_table
    }

TEMPLATE_DIR = os.path.join(PROJECT_ROOT, 'frontend', 'templates')
STATIC_DIR = os.path.join(PROJECT_ROOT, 'frontend', 'static')

if not os.path.isdir(TEMPLATE_DIR):
    TEMPLATE_DIR = os.path.join(PROJECT_ROOT, 'templates')
if not os.path.isdir(STATIC_DIR):
    STATIC_DIR = os.path.join(PROJECT_ROOT, 'static')

def create_app(config_class=Config):
    app = Flask(
        __name__,
        template_folder=TEMPLATE_DIR,
        static_folder=STATIC_DIR
    )
    app.config.from_object(config_class)

    # Initialize extensions
    db.init_app(app)

    # Automatically create tables and seed demo data if empty
    db_state = {'initialized': False}

    def _ensure_db_ready():
        if db_state['initialized']:
            return
        try:
            db.create_all()
            _ensure_saved_calculation_columns()
            from init_db import seed_initial_data
            seed_initial_data()
            db_state['initialized'] = True
        except Exception as e:
            db.session.rollback()
            print(f"[Warning] Database initialization error: {e}")

    with app.app_context():
        _ensure_db_ready()

    @app.before_request
    def ensure_db_before_request():
        g.current_user = None
        if request.endpoint == 'static':
            return
        if not db_state['initialized']:
            _ensure_db_ready()
        if 'user_id' in session:
            try:
                user = db.session.get(User, session['user_id'])
                if user is None:
                    session.clear()
                else:
                    g.current_user = user
            except Exception:
                db.session.rollback()
                g.current_user = None

    # Authentication helper decorator
    def login_required(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                if request.path.startswith('/api/'):
                    return jsonify({'success': False, 'error': 'Authentication required'}), 401
                flash('Please log in or register to access this feature.', 'warning')
                return redirect(url_for('login', next=request.url))
            return f(*args, **kwargs)
        return decorated_function

    # Context processor to inject global variables into templates
    @app.context_processor
    def inject_globals():
        current_user = getattr(g, 'current_user', None)
        if current_user is None and 'user_id' in session:
            try:
                current_user = db.session.get(User, session['user_id'])
            except Exception:
                db.session.rollback()
                current_user = None

        # Fast cached aggregate counts for nav badges or footers
        try:
            total_members = User.query.count()
            total_projects = Project.query.count()
        except Exception:
            db.session.rollback()
            total_members = 0
            total_projects = 0

        return {
            'current_user': current_user,
            'current_year': datetime.now(timezone.utc).year,
            'global_total_members': total_members,
            'global_total_projects': total_projects
        }

    # =========================================================================
    # 1. HOME PAGE (Login Page First)
    # =========================================================================
    @app.route('/')
    def index():
        if 'user_id' not in session:
            return redirect(url_for('login'))

        try:
            featured_projects = Project.query.order_by(Project.annual_generation.desc()).limit(3).all()
            latest_posts = CommunityPost.query.order_by(CommunityPost.created_at.desc()).limit(3).all()
            total_members = User.query.count()
            total_projects = Project.query.count()
            
            # Aggregate environmental metrics
            projects = Project.query.all()
            total_generation = sum(p.annual_generation for p in projects)
            total_co2 = sum(p.co2_saved_annual for p in projects)
            total_participants = sum(p.participants_count for p in projects)
        except Exception:
            featured_projects = []
            latest_posts = []
            total_members = 150
            total_projects = 5
            total_generation = 8170.0
            total_co2 = 5723.0
            total_participants = 707

        return render_template(
            'index.html',
            featured_projects=featured_projects,
            latest_posts=latest_posts,
            total_members=total_members,
            total_projects=total_projects,
            total_generation=round(total_generation, 1),
            total_co2=round(total_co2, 1),
            total_participants=total_participants
        )

    # =========================================================================
    # 2. RENEWABLE ENERGY AWARENESS
    # =========================================================================
    @app.route('/awareness')
    @login_required
    def awareness():
        selected_category = request.args.get('category', 'All')
        
        if selected_category and selected_category != 'All':
            articles = EducationalArticle.query.filter_by(category=selected_category).order_by(EducationalArticle.id.asc()).all()
            tips = EnergyTip.query.filter_by(category=selected_category).all()
        else:
            articles = EducationalArticle.query.order_by(EducationalArticle.id.asc()).all()
            tips = EnergyTip.query.order_by(EnergyTip.potential_savings_kwh.desc()).all()

        return render_template(
            'awareness.html',
            articles=articles,
            tips=tips,
            selected_category=selected_category
        )

    @app.route('/awareness/article/<slug>')
    @login_required
    def article_detail(slug):
        article = EducationalArticle.query.filter_by(slug=slug).first_or_404()
        related_articles = EducationalArticle.query.filter(EducationalArticle.id != article.id).limit(3).all()
        return render_template('article_detail.html', article=article, related_articles=related_articles)

    # =========================================================================
    # 3. ENERGY SAVINGS CALCULATOR
    # =========================================================================
    @app.route('/calculator')
    @login_required
    def calculator():
        user_calculations = []
        if 'user_id' in session:
            user_calculations = SavedCalculation.query.filter_by(user_id=session['user_id']).order_by(SavedCalculation.created_at.desc()).limit(10).all()
        return render_template('calculator.html', user_calculations=user_calculations)

    @app.route('/api/calculate-savings', methods=['POST'])
    @login_required
    def calculate_savings_api():
        data = request.get_json() or {}
        try:
            requested_source = str(data.get('energy_source', 'all')).strip().lower()
            computed = compute_all_energy_sources(data)
            sources = computed['sources']

            active_key = requested_source if requested_source in sources else 'solar'
            active = sources[active_key]

            response_payload = {
                'success': True,
                'currency_symbol': '₹',
                'currency_code': 'INR',
                'energy_source': requested_source if requested_source in ('all', 'solar', 'wind', 'hydro', 'biomass') else 'all',
                'monthly_bill': computed['monthly_bill'],
                'tariff_rate': computed['tariff_rate'],
                'monthly_kwh': computed['monthly_kwh'],
                'daily_kwh': computed['daily_kwh'],
                'annual_kwh': computed['annual_kwh'],
                'offset_percentage': computed['offset_percentage'],
                'sources': sources,
                # Top-level metrics for the active/selected source (backward compatible)
                'recommended_kw': active['recommended_kw'],
                'unit_summary': active['unit_summary'],
                'feasible': active['feasible'],
                'feasibility_message': active['feasibility_message'],
                'daily_generation': active.get('daily_generation', 0.0),
                'monthly_generation': active['monthly_generation'],
                'annual_generation': active['annual_generation'],
                'lifetime_generation': active.get('lifetime_generation', 0.0),
                'coverage_pct': active.get('coverage_pct', 100.0),
                'monthly_savings': active['monthly_savings'],
                'annual_savings': active['annual_savings'],
                'gross_cost': active.get('gross_cost', 0.0),
                'subsidy_amount': active.get('subsidy_amount', 0.0),
                'net_system_cost': active['net_system_cost'],
                'payback_years': active['payback_years'],
                'lcoe_per_kwh': active.get('lcoe_per_kwh', 0.0),
                'unit_cost_savings_pct': active.get('unit_cost_savings_pct', 0.0),
                'annual_co2_saved_tons': active['annual_co2_saved_tons'],
                'trees_equivalent': active['trees_equivalent'],
                'car_miles_avoided': active['car_miles_avoided'],
                'projection_25yr': active['projection_25yr'],
                # House Solar Power specific metrics & comparison fields
                'panels_count': sources['solar']['panels_count'],
                'panel_wattage': sources['solar'].get('panel_wattage', 400),
                'actual_built_kw': sources['solar'].get('actual_built_kw', sources['solar']['recommended_kw']),
                'required_roof_area': sources['solar']['required_roof_area'],
                'roof_adequate': sources['solar']['roof_adequate'],
                'daily_solar_generation': sources['solar'].get('daily_solar_generation', sources['solar'].get('daily_generation')),
                'monthly_solar_generation': sources['solar']['monthly_solar_generation'],
                'annual_solar_generation': sources['solar']['annual_solar_generation'],
                'lifetime_solar_generation': sources['solar'].get('lifetime_solar_generation', round(sources['solar']['annual_solar_generation'] * 25.0, 1)),
                'solar_coverage_pct': sources['solar'].get('solar_coverage_pct', 100.0),
                'solar_lcoe_per_kwh': sources['solar'].get('solar_lcoe_per_kwh', sources['solar'].get('lcoe_per_kwh')),
                'solar_cost_per_unit_savings_pct': sources['solar'].get('solar_cost_per_unit_savings_pct', sources['solar'].get('unit_cost_savings_pct')),
                'solar_subsidy': sources['solar'].get('solar_subsidy', sources['solar'].get('subsidy_amount')),
                'gross_solar_cost': sources['solar'].get('gross_solar_cost', sources['solar'].get('gross_cost')),
                'net_solar_cost': sources['solar'].get('net_solar_cost', sources['solar'].get('net_system_cost')),
            }
            return jsonify(response_payload)
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 400

    @app.route('/api/save-calculation', methods=['POST'])
    @login_required
    def save_calculation_api():
        data = request.get_json() or {}
        try:
            source_name = str(data.get('energy_source', 'Solar')).strip()
            if source_name.lower() == 'hydro':
                source_name = 'Hydro Electric'
            elif source_name.lower() in ('solar', 'wind', 'biomass'):
                source_name = source_name.capitalize()

            calc = SavedCalculation(
                user_id=session.get('user_id'),
                energy_source=source_name,
                source_details=str(data.get('source_details', '') or '')[:255] or None,
                monthly_bill=float(data.get('monthly_bill', 0)),
                monthly_kwh=float(data.get('monthly_kwh', 0)),
                tariff_rate=float(data.get('tariff_rate', 7.50)),
                roof_area_sqft=float(data.get('roof_area', 500)),
                sunlight_hours=float(data.get('sunlight_hours', 5)),
                recommended_kw=float(data.get('recommended_kw', 5)),
                monthly_savings=float(data.get('monthly_savings', 0)),
                annual_savings=float(data.get('annual_savings', 0)),
                co2_reduction_tons=float(data.get('annual_co2_saved_tons', 0)),
                trees_equivalent=int(data.get('trees_equivalent', 0)),
                payback_years=float(data.get('payback_years', 0))
            )
            db.session.add(calc)
            db.session.commit()
            return jsonify({'success': True, 'message': f'{source_name} calculation successfully saved to your profile!'})
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': str(e)}), 400

    # =========================================================================
    # 3b. PER-HOUSE SOLAR VS. BESCOM POWER COMPARISON & AWARENESS REPORT
    # =========================================================================
    @app.route('/bescom-report', methods=['GET', 'POST'])
    @login_required
    def bescom_report():
        current_user = None
        if 'user_id' in session:
            current_user = db.session.get(User, session['user_id'])

        params = {}
        if request.method == 'POST':
            params = request.form.to_dict()
        else:
            params = request.args.to_dict()

        if not params.get('consumer_name') and current_user:
            params['consumer_name'] = current_user.name
        if not params.get('house_no') and current_user and current_user.location:
            params['house_no'] = f"House in {current_user.location}"

        report = calculate_bescom_comparison(params)
        return render_template('bescom_report.html', report=report)

    @app.route('/api/bescom-compare', methods=['POST'])
    @login_required
    def api_bescom_compare():
        data = request.get_json() or {}
        try:
            report = calculate_bescom_comparison(data)
            return jsonify({'success': True, 'report': report})
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 400

    @app.route('/api/bescom-report/submit', methods=['POST'])
    @login_required
    def api_bescom_report_submit():
        data = request.get_json() or {}
        try:
            report = calculate_bescom_comparison(data)
            house_no = report['house_no']
            bescom_id = report['bescom_id']
            sub_division = report['sub_division']
            user_id = session.get('user_id')
            user_email = session.get('user_email', 'resident@community.org')
            user_name = report['consumer_name']

            ref_code = f"BESCOM-KA-{datetime.now(timezone.utc).year}-{math.floor(time.time() % 100000):05d}"

            proposal_text = (
                f"Official Household Rooftop Solar Feasibility & BESCOM Awareness Notice\n"
                f"Reference: {ref_code}\n"
                f"Consumer: {user_name} | Account/RR: {bescom_id}\n"
                f"House Address: {house_no} ({sub_division})\n"
                f"Sanctioned Load: {report['sanctioned_load_kw']} kW | Monthly Consumption: {report['monthly_kwh']} kWh/mo\n"
                f"Proposed Solar System: {report['solar_kw']} kW ({report['panels_count']} x {report['panel_wattage']}W panels)\n"
                f"Monthly Savings: ₹{report['monthly_savings']:,.0f}/mo | Annual Savings: ₹{report['annual_savings']:,.0f}/yr\n"
                f"25-Year Wealth Dividend: ₹{report['net_lifetime_savings']:,.0f} | Payback: {report['payback_years']} Years\n"
                f"CO2 Offset: {report['solar_co2_saved_annual_tons']} Tons/yr (~{report['trees_equivalent']} trees)\n"
                f"Grid Value: Avoids ~{report['td_loss_kwh']:,.0f} kWh/yr T&D losses and provides {report['solar_kw']} kW peak shaving on local 11kV distribution transformer.\n"
                f"Petition: Urging BESCOM to expedite net-metering approvals and promote natural rooftop energy adoption under KERC guidelines."
            )

            msg = FeedbackMessage(
                name=user_name[:100],
                email=user_email[:120],
                subject=f"Solar Feasibility & Awareness Proposal - {house_no} ({bescom_id})"[:150],
                category='BESCOM Solar Awareness Proposal',
                message=proposal_text,
                status='New'
            )
            db.session.add(msg)

            calc = SavedCalculation(
                user_id=user_id,
                energy_source='Solar (BESCOM)',
                source_details=f"House {house_no} | BESCOM ID: {bescom_id} | {report['solar_kw']} kW (₹{report['annual_savings']:,.0f}/yr saved)"[:255],
                monthly_bill=report['monthly_bill'],
                monthly_kwh=report['monthly_kwh'],
                tariff_rate=report['effective_bescom_tariff'],
                roof_area_sqft=report['roof_area'],
                sunlight_hours=4.8,
                recommended_kw=report['solar_kw'],
                monthly_savings=report['monthly_savings'],
                annual_savings=report['annual_savings'],
                co2_reduction_tons=report['solar_co2_saved_annual_tons'],
                trees_equivalent=report['trees_equivalent'],
                payback_years=report['payback_years']
            )
            db.session.add(calc)
            db.session.commit()

            return jsonify({
                'success': True,
                'tracking_id': ref_code,
                'message': f"Household Solar proposal successfully submitted to BESCOM Awareness Desk under Ref #{ref_code}! Also saved to your profile.",
                'report': report
            })
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': str(e)}), 400

    # =========================================================================
    # 4. COMMUNITY MANAGEMENT & FORUM
    # =========================================================================
    @app.route('/community')
    @login_required
    def community():
        category = request.args.get('category', 'All')
        query = CommunityPost.query
        if category and category != 'All':
            query = query.filter_by(category=category)
        
        posts = query.order_by(CommunityPost.created_at.desc()).all()
        categories = ['All', 'Solar Experience', 'Wind & DIY', 'Energy Tips', 'Policy & Subsidy', 'General Discussion']
        return render_template('community.html', posts=posts, categories=categories, selected_category=category)

    @app.route('/community/post', methods=['POST'])
    @login_required
    def create_post():
        title = request.form.get('title', '').strip()
        category = request.form.get('category', 'General Discussion').strip()
        content = request.form.get('content', '').strip()

        if not title or len(title) < 5:
            flash('Post title must be at least 5 characters long.', 'danger')
            return redirect(url_for('community'))

        if not content or len(content) < 15:
            flash('Please provide more details in your post (minimum 15 characters).', 'danger')
            return redirect(url_for('community'))

        post = CommunityPost(
            user_id=session['user_id'],
            title=title,
            category=category,
            content=content,
            upvotes=0
        )
        db.session.add(post)
        db.session.commit()
        flash('Your community experience/story has been posted successfully!', 'success')
        return redirect(url_for('community'))

    @app.route('/community/post/<int:post_id>/comment', methods=['POST'])
    @login_required
    def add_comment(post_id):
        post = db.get_or_404(CommunityPost, post_id)
        content = request.form.get('content', '').strip()

        if not content:
            flash('Comment cannot be empty.', 'danger')
            return redirect(url_for('community'))

        comment = PostComment(
            post_id=post.id,
            user_id=session['user_id'],
            content=content
        )
        db.session.add(comment)
        db.session.commit()
        flash('Comment added successfully!', 'success')
        return redirect(url_for('community'))

    @app.route('/api/post/<int:post_id>/upvote', methods=['POST'])
    @login_required
    def upvote_post_api(post_id):
        post = db.get_or_404(CommunityPost, post_id)
        post.upvotes += 1
        db.session.commit()
        return jsonify({'success': True, 'upvotes': post.upvotes})

    # =========================================================================
    # 5. RENEWABLE ENERGY PROJECTS
    # =========================================================================
    @app.route('/projects')
    @login_required
    def projects():
        category = request.args.get('category', 'All')
        status = request.args.get('status', 'All')

        query = Project.query
        if category and category != 'All':
            query = query.filter_by(category=category)
        if status and status != 'All':
            query = query.filter_by(status=status)

        all_projects = query.order_by(Project.created_at.desc()).all()
        return render_template(
            'projects.html',
            projects=all_projects,
            selected_category=category,
            selected_status=status
        )

    @app.route('/projects/<int:project_id>')
    @login_required
    def project_detail(project_id):
        project = db.get_or_404(Project, project_id)
        other_projects = Project.query.filter(Project.id != project.id).limit(3).all()
        return render_template('project_detail.html', project=project, other_projects=other_projects)

    @app.route('/projects/propose', methods=['POST'])
    @login_required
    def propose_project():
        title = request.form.get('title', '').strip()
        category = request.form.get('category', 'Solar').strip()
        location = request.form.get('location', '').strip()
        capacity = request.form.get('capacity', '').strip()
        budget = request.form.get('budget', 0)
        description = request.form.get('description', '').strip()
        installation_guide = request.form.get('installation_guide', '').strip()

        if not title or not location or not capacity or not description:
            flash('Please complete all required fields to propose a community project.', 'danger')
            return redirect(url_for('projects'))

        try:
            budget_val = float(budget) if budget else 0.0
        except ValueError:
            budget_val = 0.0

        # Create slug
        slug = re.sub(r'[^a-zA-Z0-9]+', '-', title.lower()).strip('-')
        existing = Project.query.filter_by(slug=slug).first()
        if existing:
            slug = f"{slug}-{int(datetime.now(timezone.utc).timestamp())}"

        try:
            cap_num = float(re.findall(r'\d+(?:\.\d+)?', capacity)[0])
            if 'mw' in capacity.lower():
                cap_num *= 1000
        except Exception:
            cap_num = 100.0

        annual_gen = round(cap_num * 1.5, 1)
        annual_co2 = round(annual_gen * 0.7, 1)

        project = Project(
            title=title,
            slug=slug,
            category=category,
            description=description,
            location=location,
            capacity=capacity,
            annual_generation=annual_gen,
            co2_saved_annual=annual_co2,
            participants_count=1,
            status='Planning',
            budget=budget_val,
            installation_guide=installation_guide or "Under community committee formulation.",
            image_url=f"{category.lower()}_project.svg",
            created_by_id=session['user_id']
        )
        db.session.add(project)
        db.session.commit()
        flash('Your community renewable energy project proposal has been submitted for review!', 'success')
        return redirect(url_for('projects'))

    # =========================================================================
    # 6. DASHBOARD
    # =========================================================================
    @app.route('/dashboard')
    @login_required
    def dashboard():
        total_users = User.query.count()
        all_projects = Project.query.all()
        total_projects_count = len(all_projects)
        active_projects_count = sum(1 for p in all_projects if p.status == 'Active')

        total_annual_generation = sum(p.annual_generation for p in all_projects)
        total_annual_co2 = sum(p.co2_saved_annual for p in all_projects)
        total_participants = sum(p.participants_count for p in all_projects)

        # Average residential rate: ₹7.50 per kWh -> 1 MWh = 1,000 kWh = ₹7,500
        estimated_community_savings = round(total_annual_generation * 7500.0, 2)

        categories = ['Solar', 'Wind', 'Hydro', 'Biomass']
        category_generation = {}
        category_counts = {}
        for cat in categories:
            projs = [p for p in all_projects if p.category == cat]
            category_generation[cat] = round(sum(p.annual_generation for p in projs), 1)
            category_counts[cat] = len(projs)

        recent_posts = CommunityPost.query.order_by(CommunityPost.created_at.desc()).limit(5).all()
        recent_feedback = FeedbackMessage.query.order_by(FeedbackMessage.created_at.desc()).limit(5).all()

        user_calculations = []
        user_posts = []
        if 'user_id' in session:
            user_calculations = SavedCalculation.query.filter_by(user_id=session['user_id']).order_by(SavedCalculation.created_at.desc()).all()
            user_posts = CommunityPost.query.filter_by(user_id=session['user_id']).all()

        return render_template(
            'dashboard.html',
            total_users=total_users,
            total_projects=total_projects_count,
            active_projects=active_projects_count,
            total_generation=round(total_annual_generation, 1),
            total_co2=round(total_annual_co2, 1),
            total_participants=total_participants,
            estimated_community_savings=estimated_community_savings,
            category_generation=category_generation,
            category_counts=category_counts,
            recent_posts=recent_posts,
            recent_feedback=recent_feedback,
            user_calculations=user_calculations,
            user_posts=user_posts
        )

    @app.route('/api/dashboard/stats')
    @login_required
    def dashboard_stats_api():
        all_projects = Project.query.all()
        categories = ['Solar', 'Wind', 'Hydro', 'Biomass']
        generation_by_source = [round(sum(p.annual_generation for p in all_projects if p.category == cat), 1) for cat in categories]
        
        months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
        monthly_trend = [420, 460, 580, 690, 810, 920, 960, 910, 780, 640, 510, 440]
        # Monthly savings in ₹ Lakhs (1 MWh = 1,000 kWh * ₹7.50 = ₹7,500; divide by 100,000 for Lakhs)
        monthly_savings = [round((m * 7500.0) / 100000.0, 1) for m in monthly_trend]

        return jsonify({
            'sources': categories,
            'generation_by_source': generation_by_source,
            'months': months,
            'monthly_generation_mwh': monthly_trend,
            'monthly_savings_k': monthly_savings
        })

    # =========================================================================
    # 7. CONTACT & FEEDBACK
    # =========================================================================
    @app.route('/contact', methods=['GET', 'POST'])
    @login_required
    def contact():
        if request.method == 'POST':
            name = request.form.get('name', '').strip()
            email = request.form.get('email', '').strip()
            subject = request.form.get('subject', '').strip()
            category = request.form.get('category', 'General Feedback').strip()
            message = request.form.get('message', '').strip()

            if not name or len(name) < 2:
                flash('Please provide your full name.', 'danger')
                return render_template('contact.html', form_data=request.form)

            email_regex = r'^[\w\.-]+@[\w\.-]+\.\w+$'
            if not email or not re.match(email_regex, email):
                flash('Please provide a valid email address.', 'danger')
                return render_template('contact.html', form_data=request.form)

            if not subject or len(subject) < 3:
                flash('Please provide a meaningful subject.', 'danger')
                return render_template('contact.html', form_data=request.form)

            if not message or len(message) < 10:
                flash('Please provide more detailed feedback or questions (at least 10 characters).', 'danger')
                return render_template('contact.html', form_data=request.form)

            feedback = FeedbackMessage(
                name=name,
                email=email,
                subject=subject,
                category=category,
                message=message,
                status='New'
            )
            db.session.add(feedback)
            db.session.commit()

            flash('Thank you! Your message and feedback have been successfully submitted. Our renewable energy team will get back to you shortly.', 'success')
            return redirect(url_for('contact'))

        return render_template('contact.html', form_data={})

    # =========================================================================
    # AUTHENTICATION
    # =========================================================================
    @app.route('/register', methods=['GET', 'POST'])
    def register():
        if 'user_id' in session:
            return redirect(url_for('index'))

        if request.method == 'POST':
            name = request.form.get('name', '').strip()
            email = request.form.get('email', '').strip().lower()
            password = request.form.get('password', '').strip()
            confirm_password = request.form.get('confirm_password', '').strip()
            location = request.form.get('location', 'Green Valley Community').strip()
            energy_interest = request.form.get('energy_interest', 'Rooftop Solar & Energy Efficiency').strip()

            if not name or len(name) < 2:
                flash('Name must be at least 2 characters long.', 'danger')
                return render_template('register.html', form_data=request.form)

            email_regex = r'^[\w\.-]+@[\w\.-]+\.\w+$'
            if not email or not re.match(email_regex, email):
                flash('Please provide a valid email address.', 'danger')
                return render_template('register.html', form_data=request.form)

            if len(password) < 6:
                flash('Password must be at least 6 characters long.', 'danger')
                return render_template('register.html', form_data=request.form)

            if password != confirm_password:
                flash('Passwords do not match.', 'danger')
                return render_template('register.html', form_data=request.form)

            try:
                existing_user = User.query.filter_by(email=email).first()
                if existing_user:
                    flash('An account with this email address already exists. Please log in.', 'warning')
                    return redirect(url_for('login'))

                user = User(
                    name=name[:100],
                    email=email[:120],
                    location=(location or 'Green Valley Community')[:100],
                    energy_interest=(energy_interest or 'Rooftop Solar & Energy Efficiency')[:100],
                    role='member'
                )
                user.set_password(password)
                db.session.add(user)
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                flash('An account with this email address already exists. Please log in.', 'warning')
                return redirect(url_for('login'))
            except Exception as e:
                db.session.rollback()
                app.logger.exception("Registration database error: %s", e)
                flash('Unable to complete registration right now due to a database error. Please try again.', 'danger')
                return render_template('register.html', form_data=request.form)

            session['user_id'] = user.id
            session['user_name'] = user.name
            session['user_email'] = user.email
            session['user_role'] = user.role

            flash(f'Welcome to the Community Renewable Energy Portal, {user.name}! Your account has been created.', 'success')
            return redirect(url_for('index'))

        return render_template('register.html', form_data={})

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        if 'user_id' in session:
            return redirect(url_for('index'))

        if request.method == 'POST':
            email = request.form.get('email', '').strip().lower()
            password = request.form.get('password', '').strip()
            next_url = request.args.get('next')

            if not email or not password:
                flash('Please provide both email and password.', 'danger')
                return render_template('login.html', email=email)

            try:
                user = User.query.filter_by(email=email).first()
            except Exception as e:
                db.session.rollback()
                app.logger.exception("Login database error: %s", e)
                flash('Unable to connect to the database right now. Please try again.', 'danger')
                return render_template('login.html', email=email)

            if not user or not user.check_password(password):
                flash('Invalid email or password. Please verify and try again.', 'danger')
                return render_template('login.html', email=email)

            session['user_id'] = user.id
            session['user_name'] = user.name
            session['user_email'] = user.email
            session['user_role'] = user.role

            flash(f'Welcome back, {user.name}!', 'success')
            if next_url and next_url.startswith('/'):
                return redirect(next_url)
            return redirect(url_for('index'))

        return render_template('login.html')

    @app.route('/logout')
    def logout():
        session.clear()
        flash('You have been logged out securely. See you soon!', 'info')
        return redirect(url_for('login'))

    @app.route('/profile', methods=['GET', 'POST'])
    @login_required
    def profile():
        user = db.get_or_404(User, session['user_id'])
        if request.method == 'POST':
            name = request.form.get('name', '').strip()
            bio = request.form.get('bio', '').strip()
            location = request.form.get('location', '').strip()
            energy_interest = request.form.get('energy_interest', '').strip()

            if not name or len(name) < 2:
                flash('Name cannot be empty.', 'danger')
                return redirect(url_for('profile'))

            user.name = name
            user.bio = bio
            user.location = location
            user.energy_interest = energy_interest
            db.session.commit()

            session['user_name'] = user.name
            flash('Your profile has been updated successfully!', 'success')
            return redirect(url_for('profile'))

        user_posts = CommunityPost.query.filter_by(user_id=user.id).order_by(CommunityPost.created_at.desc()).all()
        user_calculations = SavedCalculation.query.filter_by(user_id=user.id).order_by(SavedCalculation.created_at.desc()).all()
        return render_template('profile.html', user=user, user_posts=user_posts, user_calculations=user_calculations)

    @app.errorhandler(404)
    def page_not_found(e):
        return render_template('404.html'), 404

    @app.errorhandler(500)
    def internal_server_error(e):
        app.logger.exception("Unhandled 500 error: %s", e)
        try:
            db.session.rollback()
        except Exception:
            pass
        return render_template('500.html'), 500

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(host='0.0.0.0', port=5000, debug=True)
