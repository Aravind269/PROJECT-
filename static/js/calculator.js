/**
 * Multi-Source Renewable Energy Savings Calculator (Indian Rupee - ₹ / INR)
 * Supports Solar, Wind, Hydro Electric, Biomass/Biogas, and All-Source Comparison
 * Includes House Solar Power Generation and Cost vs. Usage Comparison Analysis
 */

let monthlyChart = null;
let projectionChart = null;
let activeSource = 'all';
let latestResults = null;

const SOURCE_META = {
  solar: {
    label: 'Solar Energy',
    icon: 'bi-sun-fill',
    color: '#f59e0b',
    bgSoft: 'rgba(245, 158, 11, 0.14)',
    badgeClass: 'badge-solar',
    unitLabel: 'Panels Needed',
  },
  wind: {
    label: 'Wind Energy',
    icon: 'bi-wind',
    color: '#0284c7',
    bgSoft: 'rgba(2, 132, 199, 0.14)',
    badgeClass: 'badge-wind',
    unitLabel: 'Turbines Needed',
  },
  hydro: {
    label: 'Hydro Electric',
    icon: 'bi-water',
    color: '#4338ca',
    bgSoft: 'rgba(67, 56, 202, 0.14)',
    badgeClass: 'badge-hydro',
    unitLabel: 'Stream Potential',
  },
  biomass: {
    label: 'Biomass / Biogas',
    icon: 'bi-tree-fill',
    color: '#10b981',
    bgSoft: 'rgba(16, 185, 129, 0.14)',
    badgeClass: 'badge-biomass',
    unitLabel: 'Feedstock Output',
  }
};

function formatINR(val, decimals = 0) {
  if (val == null || isNaN(val)) return '₹0';
  const rounded = decimals > 0 ? Number(val).toFixed(decimals) : Math.round(Number(val));
  return '₹' + Number(rounded).toLocaleString('en-IN');
}

document.addEventListener('DOMContentLoaded', function () {
  // Sync Sliders and Number Inputs across all sources
  const syncPairs = [
    { slider: 'slider-monthly-bill', input: 'input-monthly-bill' },
    { slider: 'slider-tariff-rate', input: 'input-tariff-rate' },
    { slider: 'slider-roof-area', input: 'input-roof-area' },
    { slider: 'slider-sunlight', input: 'input-sunlight' },
    { slider: 'slider-panel-wattage', input: 'input-panel-wattage' },
    { slider: 'slider-wind-speed', input: 'input-wind-speed' },
    { slider: 'slider-rotor-diameter', input: 'input-rotor-diameter' },
    { slider: 'slider-water-flow', input: 'input-water-flow' },
    { slider: 'slider-hydro-head', input: 'input-hydro-head' },
    { slider: 'slider-daily-feedstock', input: 'input-daily-feedstock' }
  ];

  syncPairs.forEach(pair => {
    const s = document.getElementById(pair.slider);
    const i = document.getElementById(pair.input);
    if (s && i) {
      s.addEventListener('input', () => {
        i.value = s.value;
        runCalculator();
      });
      i.addEventListener('input', () => {
        s.value = i.value;
        runCalculator();
      });
    }
  });

  const offsetSelect = document.getElementById('select-offset');
  if (offsetSelect) offsetSelect.addEventListener('change', runCalculator);

  const feedstockSelect = document.getElementById('select-feedstock-type');
  if (feedstockSelect) feedstockSelect.addEventListener('change', runCalculator);

  // Energy source tab buttons
  const tabBtns = document.querySelectorAll('#energy-source-tabs [data-source]');
  tabBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      switchEnergySource(btn.getAttribute('data-source'));
    });
  });

  // Save calculation button
  const saveBtn = document.getElementById('btn-save-calc');
  if (saveBtn) saveBtn.addEventListener('click', saveCalculation);

  // Print button
  const printBtn = document.getElementById('btn-print-calc');
  if (printBtn) printBtn.addEventListener('click', () => window.print());

  // Initialize default view
  switchEnergySource('all');
});

function switchEnergySource(source) {
  activeSource = source;

  // Update tab active styles
  document.querySelectorAll('#energy-source-tabs [data-source]').forEach(btn => {
    if (btn.getAttribute('data-source') === source) {
      btn.classList.add('active');
    } else {
      btn.classList.remove('active');
    }
  });

  // Show/hide parameter groups
  document.querySelectorAll('.source-input-group').forEach(group => {
    const grp = group.getAttribute('data-source-group');
    if (source === 'all' || grp === source) {
      group.classList.remove('d-none');
    } else {
      group.classList.add('d-none');
    }
  });

  // Toggle All-Sources vs Single-Source result sections
  const allView = document.getElementById('all-sources-view');
  const singleView = document.getElementById('single-source-view');
  const savePicker = document.getElementById('save-source-picker');
  const modeBadge = document.getElementById('calc-mode-badge');

  if (source === 'all') {
    if (allView) allView.classList.remove('d-none');
    if (singleView) singleView.classList.add('d-none');
    if (savePicker) savePicker.classList.remove('d-none');
    if (modeBadge) modeBadge.textContent = 'All Sources';
  } else {
    if (allView) allView.classList.add('d-none');
    if (singleView) singleView.classList.remove('d-none');
    if (savePicker) savePicker.classList.add('d-none');
    if (modeBadge) modeBadge.textContent = SOURCE_META[source].label;
  }

  runCalculator();
}

function buildSourceMetrics({
  key, label, recommendedKw, annualGenKwh, monthlyBill, annualKwh,
  tariffRate, costPerWatt, incentiveRate, co2KgPerKwh, capacityFactorPct,
  unitSummary, feasible, feasibilityMessage, extra = {}
}) {
  const monthlyGenKwh = Math.round((annualGenKwh / 12) * 10) / 10;
  const monthlyValue = monthlyGenKwh * tariffRate;
  const minGridFee = tariffRate >= 1.0
    ? Math.min(150, Math.max(50, Math.round(monthlyBill * 0.05)))
    : Math.min(12.0, Math.round(monthlyBill * 0.1 * 100) / 100);
  const newMonthlyBill = Math.max(minGridFee, Math.round((monthlyBill - monthlyValue) * 100) / 100);
  const monthlySavings = Math.max(0, Math.round((monthlyBill - newMonthlyBill) * 100) / 100);
  const annualSavings = Math.round(monthlySavings * 12);

  const grossCost = Math.round(recommendedKw * 1000 * costPerWatt);
  const subsidyAmount = extra.subsidyAmount != null ? Math.round(extra.subsidyAmount) : Math.round(grossCost * incentiveRate);
  const netSystemCost = Math.max(100, Math.round(grossCost - subsidyAmount));
  const paybackYears = annualSavings > 0 ? Math.round((netSystemCost / annualSavings) * 10) / 10 : 0;

  // LCOE Levelized Cost of Energy per unit (₹/kWh) over 25 years
  const lifetimeGenKwh = Math.round(annualGenKwh * 25);
  const lcoePerKwh = lifetimeGenKwh > 0 ? Math.round((netSystemCost / lifetimeGenKwh) * 100) / 100 : 0;
  const unitCostSavingsPct = tariffRate > 0 ? Math.max(0, Math.round(((tariffRate - lcoePerKwh) / tariffRate) * 1000) / 10) : 0;
  const dailyGenKwh = Math.round((annualGenKwh / 365) * 10) / 10;
  const coveragePct = annualKwh > 0 ? Math.round((annualGenKwh / annualKwh) * 100) : 100;
  const lifetimeSavings = Math.round(annualSavings * 25);
  const lifetimeNetProfit = Math.round(lifetimeSavings - netSystemCost);
  const roiPct = netSystemCost > 0 ? Math.round((lifetimeNetProfit / netSystemCost) * 100) : 0;

  const annualCo2Tons = Math.round(annualGenKwh * (co2KgPerKwh / 1000) * 100) / 100;
  const treesEquiv = Math.round((annualCo2Tons * 1000) / 21.77);
  const carMiles = Math.round(annualCo2Tons * 2480);

  return {
    key,
    label,
    recommendedKw,
    dailyGenKwh,
    monthlyGenKwh,
    annualGenKwh: Math.round(annualGenKwh),
    lifetimeGenKwh,
    coveragePct,
    newMonthlyBill,
    monthlySavings,
    annualSavings,
    grossCost,
    subsidyAmount,
    netSystemCost,
    paybackYears,
    lcoePerKwh,
    unitCostSavingsPct,
    lifetimeSavings,
    lifetimeNetProfit,
    roiPct,
    annualCo2Tons,
    treesEquiv,
    carMiles,
    capacityFactorPct,
    unitSummary,
    feasible,
    feasibilityMessage,
    ...extra
  };
}

function computeAllSourcesClient() {
  const monthlyBill = Math.max(10, parseFloat(getVal('input-monthly-bill')) || 3000);
  const tariffRate = Math.max(0.04, Math.min(100.0, parseFloat(getVal('input-tariff-rate')) || 7.50));
  const offsetPct = Math.max(0.2, Math.min(2.0, (parseFloat(getVal('select-offset')) || 100) / 100));

  const roofArea = Math.max(50, parseFloat(getVal('input-roof-area')) || 500);
  const sunHours = Math.max(2.5, Math.min(8.0, parseFloat(getVal('input-sunlight')) || 5.0));
  const panelWattage = Math.max(250, Math.min(700, parseInt(getVal('input-panel-wattage')) || 400));

  const windSpeed = Math.max(3.0, Math.min(15.0, parseFloat(getVal('input-wind-speed')) || 6.0));
  const rotorDiameter = Math.max(2.0, Math.min(30.0, parseFloat(getVal('input-rotor-diameter')) || 6.0));

  const waterFlow = Math.max(5.0, Math.min(1000.0, parseFloat(getVal('input-water-flow')) || 45.0));
  const hydroHead = Math.max(2.0, Math.min(150.0, parseFloat(getVal('input-hydro-head')) || 12.0));

  const dailyFeedstock = Math.max(5.0, Math.min(2000.0, parseFloat(getVal('input-daily-feedstock')) || 50.0));
  const feedstockType = getVal('select-feedstock-type') || 'agricultural';
  const feedstockMap = {
    agricultural: { label: 'Crop & Agri Residue', yieldM3: 0.42 },
    manure: { label: 'Livestock Manure', yieldM3: 0.30 },
    food_waste: { label: 'Food & Organic Waste', yieldM3: 0.50 }
  };
  const feedstockInfo = feedstockMap[feedstockType] || feedstockMap.agricultural;

  const monthlyKwh = monthlyBill / tariffRate;
  const annualKwh = monthlyKwh * 12;
  const dailyKwh = monthlyKwh / 30;
  const targetAnnualKwh = annualKwh * offsetPct;

  // Indian benchmark costs in INR (₹/Watt)
  const isLegacyUsd = tariffRate < 1.0;
  const solarCostPerWatt = isLegacyUsd ? 2.80 : 55.0; // ₹55/W in India
  const windCostPerWatt = isLegacyUsd ? 3.20 : 65.0;  // ₹65/W
  const hydroCostPerWatt = isLegacyUsd ? 3.50 : 75.0; // ₹75/W
  const biomassCostPerWatt = isLegacyUsd ? 3.80 : 80.0; // ₹80/W

  // 1. Solar Photovoltaic for House
  const solarPR = 0.78;
  const solarKw = Math.max(0.5, Math.round((targetAnnualKwh / (sunHours * 365 * solarPR)) * 100) / 100);
  const solarAnnualGen = solarKw * sunHours * 365 * solarPR;
  const solarMonthlyGen = solarAnnualGen / 12;
  const solarDailyGen = solarAnnualGen / 365;
  const solarLifetimeGen = solarAnnualGen * 25;

  const panelsCount = Math.max(1, Math.round((solarKw * 1000) / panelWattage));
  const actualBuiltKw = Math.round(((panelsCount * panelWattage) / 1000) * 100) / 100;
  const reqRoofArea = Math.round(solarKw * 75 * 10) / 10;
  const solarFeasible = roofArea >= reqRoofArea;
  const solarCf = Math.round(((sunHours * solarPR) / 24) * 1000) / 10;

  const grossSolarCost = Math.round(solarKw * 1000 * solarCostPerWatt);
  let solarSubsidy = 0;
  if (isLegacyUsd) {
    solarSubsidy = Math.round(grossSolarCost * 0.30);
  } else {
    // PM Surya Ghar Muft Bijli Yojana subsidy slab
    if (solarKw <= 1.2) {
      solarSubsidy = Math.min(grossSolarCost * 0.6, 30000);
    } else if (solarKw <= 2.2) {
      solarSubsidy = Math.min(grossSolarCost * 0.5, 60000);
    } else {
      solarSubsidy = Math.min(grossSolarCost * 0.4, 78000);
    }
  }

  const solar = buildSourceMetrics({
    key: 'solar',
    label: 'Solar Energy',
    recommendedKw: solarKw,
    annualGenKwh: solarAnnualGen,
    monthlyBill,
    annualKwh,
    tariffRate,
    costPerWatt: solarCostPerWatt,
    incentiveRate: grossSolarCost > 0 ? solarSubsidy / grossSolarCost : 0.3,
    co2KgPerKwh: isLegacyUsd ? 0.709 : 0.820,
    capacityFactorPct: solarCf,
    unitSummary: `${panelsCount} Panels (${panelWattage}W)`,
    feasible: solarFeasible,
    feasibilityMessage: solarFeasible
      ? `Roof space is adequate (Needs ~${reqRoofArea} sq.ft, Available: ${Math.round(roofArea)} sq.ft)`
      : `Space tight: Needs ~${reqRoofArea} sq.ft (Available: ${Math.round(roofArea)} sq.ft)`,
    extra: {
      panelsCount,
      panelWattage,
      actualBuiltKw,
      reqRoofArea,
      solarFeasible,
      solarDailyGen: Math.round(solarDailyGen * 10) / 10,
      solarMonthlyGen: Math.round(solarMonthlyGen * 10) / 10,
      solarAnnualGen: Math.round(solarAnnualGen),
      solarLifetimeGen: Math.round(solarLifetimeGen),
      subsidyAmount: solarSubsidy,
      grossCost: grossSolarCost,
      coveragePct: Math.round((solarAnnualGen / Math.max(1, annualKwh)) * 100)
    }
  });

  // 2. Wind Energy
  const windCf = Math.min(0.48, Math.max(0.12, 0.055 * (windSpeed - 1.5)));
  const windKw = Math.max(0.5, Math.round((targetAnnualKwh / (8760 * windCf)) * 100) / 100);
  const windAnnualGen = windKw * 8760 * windCf;
  const sweptArea = Math.PI * Math.pow(rotorDiameter / 2, 2);
  const singleTurbineAvgKw = (0.5 * 1.225 * sweptArea * Math.pow(windSpeed, 3) * 1.91 * 0.34) / 1000;
  const singleTurbineAnnualKwh = singleTurbineAvgKw * 8760;
  const turbinesNeeded = Math.max(1, Math.ceil(targetAnnualKwh / Math.max(100, singleTurbineAnnualKwh)));
  const windFeasible = windSpeed >= 4.5 && turbinesNeeded <= 2;
  const wind = buildSourceMetrics({
    key: 'wind',
    label: 'Wind Energy',
    recommendedKw: windKw,
    annualGenKwh: windAnnualGen,
    monthlyBill,
    annualKwh,
    tariffRate,
    costPerWatt: windCostPerWatt,
    incentiveRate: 0.30,
    co2KgPerKwh: isLegacyUsd ? 0.709 : 0.820,
    capacityFactorPct: Math.round(windCf * 1000) / 10,
    unitSummary: `${turbinesNeeded} Turbine(s) (${rotorDiameter.toFixed(1)}m)`,
    feasible: windFeasible,
    feasibilityMessage: windFeasible
      ? `Good wind resource (${windSpeed.toFixed(1)} m/s): ${turbinesNeeded} turbine(s) meets target`
      : `Low wind (${windSpeed.toFixed(1)} m/s) or larger rotor needed (${turbinesNeeded} units required)`
  });

  // 3. Hydro Electric Energy
  const hydroCf = 0.75;
  const hydroKw = Math.max(0.3, Math.round((targetAnnualKwh / (8760 * hydroCf)) * 100) / 100);
  const hydroAnnualGen = hydroKw * 8760 * hydroCf;
  const siteHydroKw = Math.round(9.81 * (waterFlow / 1000) * hydroHead * 0.65 * 100) / 100;
  const hydroFeasible = siteHydroKw >= hydroKw;
  const hydro = buildSourceMetrics({
    key: 'hydro',
    label: 'Hydro Electric',
    recommendedKw: hydroKw,
    annualGenKwh: hydroAnnualGen,
    monthlyBill,
    annualKwh,
    tariffRate,
    costPerWatt: hydroCostPerWatt,
    incentiveRate: 0.30,
    co2KgPerKwh: isLegacyUsd ? 0.709 : 0.820,
    capacityFactorPct: 75.0,
    unitSummary: `${siteHydroKw} kW Stream Potential`,
    feasible: hydroFeasible,
    feasibilityMessage: hydroFeasible
      ? `Stream potential (${siteHydroKw} kW) exceeds ${hydroKw} kW needed (24/7 baseload)`
      : `Stream potential (${siteHydroKw} kW) below ${hydroKw} kW needed; increase flow or head`
  });

  // 4. Biomass / Biogas Energy
  const biomassCf = 0.75;
  const biomassKw = Math.max(0.5, Math.round((targetAnnualKwh / (8760 * biomassCf)) * 100) / 100);
  const biomassAnnualGen = biomassKw * 8760 * biomassCf;
  const dailyBiogasM3 = dailyFeedstock * feedstockInfo.yieldM3;
  const dailyPotentialKwh = Math.round(dailyBiogasM3 * 1.92 * 10) / 10;
  const annualPotentialKwh = Math.round(dailyPotentialKwh * 365);
  const biomassFeasible = annualPotentialKwh >= targetAnnualKwh;
  const biomass = buildSourceMetrics({
    key: 'biomass',
    label: 'Biomass / Biogas',
    recommendedKw: biomassKw,
    annualGenKwh: biomassAnnualGen,
    monthlyBill,
    annualKwh,
    tariffRate,
    costPerWatt: biomassCostPerWatt,
    incentiveRate: 0.30,
    co2KgPerKwh: isLegacyUsd ? 0.650 : 0.720,
    capacityFactorPct: 75.0,
    unitSummary: `${Math.round(dailyFeedstock)} kg/d (${dailyPotentialKwh} kWh/d)`,
    feasible: biomassFeasible,
    feasibilityMessage: biomassFeasible
      ? `Feedstock (${Math.round(dailyFeedstock)} kg/day ${feedstockInfo.label}) supplies ${annualPotentialKwh.toLocaleString()} kWh/yr`
      : `Feedstock produces ${annualPotentialKwh.toLocaleString()} kWh/yr vs ${Math.round(targetAnnualKwh).toLocaleString()} kWh/yr target`
  });

  return {
    monthlyBill,
    tariffRate,
    monthlyKwh: Math.round(monthlyKwh),
    dailyKwh: Math.round(dailyKwh * 10) / 10,
    annualKwh: Math.round(annualKwh),
    roofArea,
    sunHours,
    panelWattage,
    sources: { solar, wind, hydro, biomass }
  };
}

function runCalculator() {
  if (!document.getElementById('input-monthly-bill')) return;

  latestResults = computeAllSourcesClient();
  const { monthlyBill, monthlyKwh, dailyKwh, annualKwh, tariffRate, sources } = latestResults;

  // Always update the Solar House Power & Cost Comparison card
  renderSolarHouseComparison(sources.solar, monthlyBill, monthlyKwh, dailyKwh, annualKwh, tariffRate);

  if (activeSource === 'all') {
    renderAllSourcesView(monthlyBill, monthlyKwh, annualKwh, sources);
    updateAllSourcesCharts(monthlyBill, annualKwh, tariffRate, sources);
    const statusEl = document.getElementById('calc-feasibility-status');
    if (statusEl) {
      const feasibleCount = Object.values(sources).filter(s => s.feasible).length;
      statusEl.innerHTML = `<span class="badge bg-info-subtle text-primary border border-info-subtle"><i class="bi bi-check2-all me-1"></i> ${feasibleCount} of 4 renewable options meet your site parameters</span>`;
    }
  } else {
    const active = sources[activeSource];
    renderSingleSourceView(active);
    updateSingleSourceCharts(monthlyBill, annualKwh, tariffRate, active);
  }
}

function renderSolarHouseComparison(solar, monthlyBill, monthlyKwh, dailyKwh, annualKwh, tariffRate) {
  // Total Power Generated After Building Solar Panels (Per House)
  setText('solar-house-panels-count', `${solar.panelsCount} Panels`);
  setText('solar-house-built-kw', `${solar.actualBuiltKw || solar.recommendedKw} kW Capacity`);
  setText('solar-house-daily-power', `${solar.solarDailyGen || solar.dailyGenKwh} kWh/day`);
  setText('solar-house-monthly-power', `${Math.round(solar.solarMonthlyGen || solar.monthlyGenKwh).toLocaleString('en-IN')} kWh/month`);
  setText('solar-house-annual-power', `${Math.round(solar.solarAnnualGen || solar.annualGenKwh).toLocaleString('en-IN')} kWh/year`);
  setText('solar-house-lifetime-power', `${Math.round(solar.solarLifetimeGen || solar.lifetimeGenKwh).toLocaleString('en-IN')} kWh`);
  setText('solar-house-coverage-pct', `${solar.coveragePct}%`);

  // Estimated Cost vs Current Usage Comparison
  setText('compare-current-bill', formatINR(monthlyBill) + '/mo');
  setText('compare-solar-bill', formatINR(solar.newMonthlyBill) + '/mo');
  setText('compare-monthly-savings', formatINR(solar.monthlySavings) + '/mo');
  setText('compare-annual-savings', formatINR(solar.annualSavings) + '/yr');

  setText('compare-current-usage', `${monthlyKwh.toLocaleString('en-IN')} kWh/mo`);
  setText('compare-solar-generation', `${Math.round(solar.solarMonthlyGen || solar.monthlyGenKwh).toLocaleString('en-IN')} kWh/mo`);

  setText('compare-grid-rate', formatINR(tariffRate, 2) + '/kWh');
  setText('compare-solar-lcoe', formatINR(solar.lcoePerKwh, 2) + '/kWh');
  setText('compare-unit-savings-pct', `${solar.unitCostSavingsPct}% cheaper`);

  setText('compare-gross-cost', formatINR(solar.grossCost));
  setText('compare-subsidy', '-' + formatINR(solar.subsidyAmount));
  setText('compare-net-cost', formatINR(solar.netSystemCost));
  setText('compare-payback-years', `${solar.paybackYears} Years`);
  setText('compare-lifetime-profit', formatINR(solar.lifetimeNetProfit));
  setText('compare-lifetime-roi', `${solar.roiPct}%`);

  // Progress meter of solar generation vs household usage
  const solarMeter = document.getElementById('solar-coverage-progress');
  if (solarMeter) {
    const pct = Math.min(100, solar.coveragePct);
    solarMeter.style.width = pct + '%';
    solarMeter.setAttribute('aria-valuenow', pct);
    solarMeter.textContent = `${solar.coveragePct}% Covered by Solar`;
  }
}

function renderAllSourcesView(monthlyBill, monthlyKwh, annualKwh, sources) {
  setText('all-monthly-bill', formatINR(monthlyBill));
  setText('all-monthly-kwh', `${monthlyKwh.toLocaleString('en-IN')} kWh`);
  setText('all-annual-kwh', `${annualKwh.toLocaleString('en-IN')} kWh`);

  const cardsContainer = document.getElementById('all-sources-cards');
  const tableBody = document.getElementById('all-sources-table-body');
  if (!cardsContainer || !tableBody) return;

  const order = ['solar', 'wind', 'hydro', 'biomass'];
  cardsContainer.innerHTML = order.map(key => {
    const s = sources[key];
    const meta = SOURCE_META[key];
    const statusBadge = s.feasible
      ? '<span class="badge bg-success-subtle text-success border border-success-subtle">Feasible</span>'
      : '<span class="badge bg-warning-subtle text-warning border border-warning-subtle">Site Limited</span>';

    return `
      <div class="col-md-6">
        <div class="p-3 bg-white rounded-4 border shadow-sm h-100 d-flex flex-column">
          <div class="d-flex justify-content-between align-items-center mb-2">
            <div class="d-flex align-items-center gap-2">
              <span class="rounded-3 d-inline-flex align-items-center justify-content-center" style="width:36px;height:36px;background:${meta.bgSoft};color:${meta.color};">
                <i class="bi ${meta.icon} fs-5"></i>
              </span>
              <div>
                <h6 class="fw-bold mb-0 text-dark">${s.label}</h6>
                <small class="text-muted">${s.capacityFactorPct}% Cap. Factor</small>
              </div>
            </div>
            ${statusBadge}
          </div>
          <div class="row g-2 text-center my-2">
            <div class="col-6">
              <div class="p-2 bg-light rounded-3">
                <div class="fw-bold text-dark">${s.recommendedKw} kW</div>
                <small class="text-muted" style="font-size:0.75rem;">System Size</small>
              </div>
            </div>
            <div class="col-6">
              <div class="p-2 bg-light rounded-3">
                <div class="fw-bold text-success">${formatINR(s.monthlySavings)}/mo</div>
                <small class="text-muted" style="font-size:0.75rem;">Monthly Savings</small>
              </div>
            </div>
            <div class="col-6">
              <div class="p-2 bg-light rounded-3">
                <div class="fw-bold text-primary">${formatINR(s.netSystemCost)}</div>
                <small class="text-muted" style="font-size:0.75rem;">Net Cost</small>
              </div>
            </div>
            <div class="col-6">
              <div class="p-2 bg-light rounded-3">
                <div class="fw-bold text-dark">${s.paybackYears} Yrs</div>
                <small class="text-muted" style="font-size:0.75rem;">Payback • ${s.annualCo2Tons}t CO₂</small>
              </div>
            </div>
          </div>
          <small class="text-muted mb-2 flex-grow-1">${s.unitSummary}</small>
          <button type="button" class="btn btn-sm btn-outline-secondary w-100 fw-semibold" onclick="switchEnergySource('${key}')">
            Inspect ${s.label} Details <i class="bi bi-arrow-right ms-1"></i>
          </button>
        </div>
      </div>
    `;
  }).join('');

  tableBody.innerHTML = order.map(key => {
    const s = sources[key];
    const meta = SOURCE_META[key];
    return `
      <tr>
        <td class="fw-semibold text-dark">
          <i class="bi ${meta.icon} me-1" style="color:${meta.color};"></i> ${s.label}
        </td>
        <td><span class="badge bg-light text-dark border">${s.recommendedKw} kW</span><br><small class="text-muted">${s.unitSummary}</small></td>
        <td class="text-success fw-bold">${formatINR(s.annualSavings)}/yr</td>
        <td>${formatINR(s.netSystemCost)}</td>
        <td>${s.paybackYears} Yrs</td>
        <td>${s.annualCo2Tons} t/yr</td>
        <td>${s.feasible ? '<span class="text-success fw-semibold">Adequate</span>' : '<span class="text-warning fw-semibold">Limited</span>'}</td>
      </tr>
    `;
  }).join('');
}

function renderSingleSourceView(s) {
  const meta = SOURCE_META[s.key];
  setText('calc-source-badge', `${s.label} • Estimated Specification`);
  setText('calc-recommended-kw', `${s.recommendedKw} kW`);
  setText('calc-monthly-savings', formatINR(s.monthlySavings));
  setText('calc-annual-savings', formatINR(s.annualSavings));
  setText('calc-unit-label', meta.unitLabel);
  setText('calc-unit-summary', s.unitSummary);
  setText('calc-generation', `${Math.round(s.monthlyGenKwh).toLocaleString('en-IN')} kWh/mo`);
  setText('calc-payback-years', `${s.paybackYears} Years`);
  setText('calc-net-cost', formatINR(s.netSystemCost));
  setText('calc-co2-tons', `${s.annualCo2Tons} Tons`);
  setText('calc-trees-count', `${s.treesEquiv.toLocaleString('en-IN')} Trees`);
  setText('calc-car-miles', `${s.carMiles.toLocaleString('en-IN')}`);

  const statusEl = document.getElementById('calc-feasibility-status');
  if (statusEl) {
    if (s.feasible) {
      statusEl.innerHTML = `<span class="badge bg-success-subtle text-success border border-success-subtle text-wrap"><i class="bi bi-check-circle me-1"></i> ${s.feasibilityMessage}</span>`;
    } else {
      statusEl.innerHTML = `<span class="badge bg-warning-subtle text-warning border border-warning-subtle text-wrap"><i class="bi bi-exclamation-triangle me-1"></i> ${s.feasibilityMessage}</span>`;
    }
  }
}

function updateAllSourcesCharts(monthlyBill, annualKwh, tariffRate, sources) {
  setText('chart1-title', 'Monthly Savings vs. Remaining Grid Bill (₹)');
  setText('chart1-subtitle', 'Comparing monthly bill savings and remaining utility bill across Solar, Wind, Hydro Electric, and Biomass.');
  setText('chart2-title', '25-Year Cumulative Savings Projection (₹)');
  setText('chart2-subtitle', 'Comparing 25-year avoided energy expenditures across all four renewable sources vs remaining on 100% grid power.');

  const ctx1 = document.getElementById('monthlyCostChart');
  if (ctx1) {
    const order = ['solar', 'wind', 'hydro', 'biomass'];
    const labels = order.map(k => sources[k].label);
    const savingsData = order.map(k => sources[k].monthlySavings);
    const residualBillData = order.map(k => sources[k].newMonthlyBill);

    const chartData = {
      labels,
      datasets: [
        {
          label: 'Monthly Savings (₹)',
          data: savingsData,
          backgroundColor: 'rgba(16, 185, 129, 0.85)',
          borderColor: '#059669',
          borderWidth: 1.5,
          borderRadius: 6
        },
        {
          label: 'Remaining Monthly Grid Bill (₹)',
          data: residualBillData,
          backgroundColor: 'rgba(2, 132, 199, 0.75)',
          borderColor: '#0284c7',
          borderWidth: 1.5,
          borderRadius: 6
        }
      ]
    };

    if (monthlyChart) monthlyChart.destroy();
    monthlyChart = new Chart(ctx1, {
      type: 'bar',
      data: chartData,
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: 'top' },
          tooltip: {
            callbacks: { label: ctx => ` ${ctx.dataset.label}: ₹${Math.round(ctx.raw).toLocaleString('en-IN')}` }
          }
        },
        scales: {
          y: {
            beginAtZero: true,
            ticks: { callback: val => `₹${Number(val).toLocaleString('en-IN')}` },
            grid: { color: '#f1f5f9' }
          },
          x: { grid: { display: false } }
        }
      }
    });
  }

  const ctx2 = document.getElementById('projectionChart');
  if (ctx2) {
    const years = [1, 5, 10, 15, 20, 25];
    const gridCosts = computeProjectionSeries(annualKwh * tariffRate, years);
    const datasets = ['solar', 'wind', 'hydro', 'biomass'].map(key => ({
      label: `${sources[key].label} Savings (₹)`,
      data: computeProjectionSeries(sources[key].annualSavings, years),
      borderColor: SOURCE_META[key].color,
      backgroundColor: SOURCE_META[key].bgSoft,
      tension: 0.35,
      borderWidth: 2.5,
      pointRadius: 4
    }));

    datasets.push({
      label: 'Cost If Remaining on 100% Grid (₹)',
      data: gridCosts,
      borderColor: '#ef4444',
      borderDash: [5, 5],
      tension: 0.35,
      borderWidth: 2,
      pointRadius: 3
    });

    if (projectionChart) projectionChart.destroy();
    projectionChart = new Chart(ctx2, {
      type: 'line',
      data: { labels: years.map(y => `Year ${y}`), datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { position: 'top', labels: { boxWidth: 12, font: { weight: 600 } } },
          tooltip: {
            callbacks: { label: ctx => ` ${ctx.dataset.label}: ₹${Math.round(ctx.raw).toLocaleString('en-IN')}` }
          }
        },
        scales: {
          y: {
            ticks: { callback: val => val >= 100000 ? `₹${(val / 100000).toFixed(1)}L` : `₹${(val / 1000).toFixed(0)}k` },
            grid: { color: '#f1f5f9' }
          },
          x: { grid: { display: false } }
        }
      }
    });
  }
}

function updateSingleSourceCharts(monthlyBill, annualKwh, tariffRate, s) {
  setText('chart1-title', `${s.label}: Monthly Electricity Bill Comparison (₹)`);
  setText('chart1-subtitle', `Comparing your current grid bill versus your projected bill with ${s.label.toLowerCase()}.`);
  setText('chart2-title', `${s.label}: 25-Year Cumulative Savings Projection (₹)`);
  setText('chart2-subtitle', 'Simulates 25-year total avoided energy expenditures factoring in a standard 3% annual utility rate escalation.');

  const ctx1 = document.getElementById('monthlyCostChart');
  if (ctx1) {
    const data = {
      labels: ['Current Electric Bill', `Bill With ${s.label}`, 'Monthly Savings'],
      datasets: [{
        label: 'Monthly Amount (₹)',
        data: [monthlyBill, s.newMonthlyBill, s.monthlySavings],
        backgroundColor: [
          'rgba(239, 68, 68, 0.85)',
          'rgba(2, 132, 199, 0.85)',
          'rgba(16, 185, 129, 0.85)'
        ],
        borderColor: ['#dc2626', '#0284c7', '#059669'],
        borderWidth: 1.5,
        borderRadius: 8
      }]
    };

    if (monthlyChart) monthlyChart.destroy();
    monthlyChart = new Chart(ctx1, {
      type: 'bar',
      data,
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: ctx => ` ₹${Math.round(ctx.raw).toLocaleString('en-IN')}` } }
        },
        scales: {
          y: {
            beginAtZero: true,
            ticks: { callback: val => `₹${Number(val).toLocaleString('en-IN')}` },
            grid: { color: '#f1f5f9' }
          },
          x: { grid: { display: false } }
        }
      }
    });
  }

  const ctx2 = document.getElementById('projectionChart');
  if (ctx2) {
    const years = [1, 5, 10, 15, 20, 25];
    const cumulativeSavings = computeProjectionSeries(s.annualSavings, years);
    const cumulativeWithout = computeProjectionSeries(annualKwh * tariffRate, years);

    if (projectionChart) projectionChart.destroy();
    projectionChart = new Chart(ctx2, {
      type: 'line',
      data: {
        labels: years.map(y => `Year ${y}`),
        datasets: [
          {
            label: `Cumulative ${s.label} Savings (₹)`,
            data: cumulativeSavings,
            borderColor: '#10b981',
            backgroundColor: 'rgba(16, 185, 129, 0.15)',
            fill: true,
            tension: 0.35,
            borderWidth: 3,
            pointBackgroundColor: '#047857',
            pointRadius: 5
          },
          {
            label: 'Cost If Remaining on 100% Grid (₹)',
            data: cumulativeWithout,
            borderColor: '#ef4444',
            backgroundColor: 'rgba(239, 68, 68, 0.05)',
            borderDash: [5, 5],
            tension: 0.35,
            borderWidth: 2,
            pointBackgroundColor: '#b91c1c',
            pointRadius: 4
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { position: 'top', labels: { font: { weight: 600 } } },
          tooltip: { callbacks: { label: ctx => ` ${ctx.dataset.label}: ₹${Math.round(ctx.raw).toLocaleString('en-IN')}` } }
        },
        scales: {
          y: {
            ticks: { callback: val => val >= 100000 ? `₹${(val / 100000).toFixed(1)}L` : `₹${(val / 1000).toFixed(0)}k` },
            grid: { color: '#f1f5f9' }
          },
          x: { grid: { display: false } }
        }
      }
    });
  }
}

function computeProjectionSeries(annualAmount, years) {
  const series = [];
  let accum = 0;
  let rateFactor = 1.0;
  for (let y = 1; y <= 25; y++) {
    rateFactor *= 1.03;
    accum += annualAmount * rateFactor;
    if (years.includes(y)) {
      series.push(Math.round(accum));
    }
  }
  return series;
}

function saveCalculation() {
  if (!latestResults) return;
  const saveBtn = document.getElementById('btn-save-calc');
  const alertContainer = document.getElementById('calc-save-status');

  const sourceKey = activeSource === 'all'
    ? (getVal('select-save-source') || 'solar')
    : activeSource;
  const s = latestResults.sources[sourceKey];

  const payload = {
    energy_source: s.label,
    source_details: s.unitSummary,
    monthly_bill: latestResults.monthlyBill,
    monthly_kwh: latestResults.monthlyKwh,
    tariff_rate: latestResults.tariffRate,
    roof_area: latestResults.roofArea,
    sunlight_hours: latestResults.sunHours,
    recommended_kw: s.recommendedKw,
    monthly_savings: s.monthlySavings,
    annual_savings: s.annualSavings,
    annual_co2_saved_tons: s.annualCo2Tons,
    trees_equivalent: s.treesEquiv,
    payback_years: s.paybackYears
  };

  saveBtn.disabled = true;
  saveBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Saving...';

  fetch('/api/save-calculation', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  })
  .then(res => {
    if (res.status === 401 || res.redirected) {
      window.location.href = '/login?next=/calculator';
      return;
    }
    return res.json();
  })
  .then(data => {
    saveBtn.disabled = false;
    saveBtn.innerHTML = '<i class="bi bi-bookmark-check me-1"></i> Save Calculation to Profile';

    if (alertContainer) {
      if (data && data.success) {
        alertContainer.innerHTML = `
          <div class="alert alert-success alert-dismissible fade show mt-3" role="alert">
            <i class="bi bi-check-circle-fill me-2"></i> ${data.message}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
          </div>
        `;
      } else {
        alertContainer.innerHTML = `
          <div class="alert alert-warning alert-dismissible fade show mt-3" role="alert">
            <i class="bi bi-exclamation-triangle-fill me-2"></i> ${data ? data.error : 'Please log in to save calculations.'}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
          </div>
        `;
      }
    }
  })
  .catch(err => {
    saveBtn.disabled = false;
    saveBtn.innerHTML = '<i class="bi bi-bookmark-check me-1"></i> Save Calculation to Profile';
    console.error('Error saving calculation:', err);
  });
}

function getVal(id) {
  const el = document.getElementById(id);
  return el ? el.value : null;
}

function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}
