"""
Comprehensive Test Suite for Community Renewable Energy Awareness and Management Portal
"""
import py_loader
import unittest
import json
import time
from app import create_app
from models import db, User, Project, CommunityPost, FeedbackMessage, SavedCalculation


class CommunityPortalTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config['TESTING'] = True
        self.app.config['WTF_CSRF_ENABLED'] = False
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()

    def tearDown(self):
        self.ctx.pop()

    def _login_test_user(self):
        unique_email = f"tester_{int(time.time() * 1000000)}@community.org"
        reg_data = {
            'name': 'Test Member',
            'email': unique_email,
            'password': 'password123',
            'confirm_password': 'password123',
            'location': 'Portland, OR',
            'energy_interest': 'Wind & Microgrids'
        }
        res = self.client.post('/register', data=reg_data, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        return unique_email

    def test_00_login_page_first(self):
        """Test unauthenticated root URL redirects to login page first"""
        res = self.client.get('/')
        self.assertEqual(res.status_code, 302)
        self.assertIn('/login', res.headers.get('Location', ''))

        res_follow = self.client.get('/', follow_redirects=True)
        self.assertEqual(res_follow.status_code, 200)
        self.assertIn(b'Member Log In', res_follow.data)

    def test_01_home_page_after_login(self):
        """Test home page loads with HTTP 200 after authentication"""
        self._login_test_user()
        res = self.client.get('/')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Community Renewable Energy Awareness', res.data)
        self.assertIn(b'Solar Energy', res.data)
        self.assertIn(b'Wind Energy', res.data)

    def test_02_awareness_page(self):
        """Test awareness page and source details"""
        self._login_test_user()
        res = self.client.get('/awareness')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Understanding Renewable Energy Sources', res.data)
        self.assertIn(b'Solar Energy', res.data)
        self.assertIn(b'Pollution', res.data)

    def test_03_article_detail(self):
        """Test educational article detail page"""
        self._login_test_user()
        res = self.client.get('/awareness/article/complete-guide-to-solar-pv')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'The Complete Guide to Solar Photovoltaic Systems', res.data)

    def test_04_calculator_page(self):
        """Test multi-source calculator page loads"""
        self._login_test_user()
        res = self.client.get('/calculator')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Renewable Energy Savings Calculator', res.data)
        self.assertIn(b'Wind Energy', res.data)
        self.assertIn(b'Hydro Electric', res.data)
        self.assertIn(b'Biomass', res.data)
        self.assertIn(b'monthlyCostChart', res.data)

    def test_05_calculator_api_all_sources(self):
        """Test dynamic calculation API endpoint across Solar, Wind, Hydro Electric, and Biomass"""
        self._login_test_user()
        base_payload = {
            'monthly_bill': 180,
            'tariff_rate': 0.16,
            'roof_area': 600,
            'sunlight_hours': 5.0,
            'wind_speed': 6.5,
            'rotor_diameter': 6.0,
            'water_flow': 50.0,
            'hydro_head': 14.0,
            'daily_feedstock': 60.0,
            'feedstock_type': 'agricultural',
            'offset_percentage': 100
        }

        for src in ('all', 'solar', 'wind', 'hydro', 'biomass'):
            payload = dict(base_payload, energy_source=src)
            res = self.client.post(
                '/api/calculate-savings',
                data=json.dumps(payload),
                content_type='application/json'
            )
            self.assertEqual(res.status_code, 200)
            data = json.loads(res.data)
            self.assertTrue(data['success'])
            self.assertGreater(data['recommended_kw'], 0)
            self.assertGreater(data['monthly_savings'], 0)
            self.assertGreater(data['annual_co2_saved_tons'], 0)
            self.assertIn('sources', data)
            for key in ('solar', 'wind', 'hydro', 'biomass'):
                self.assertIn(key, data['sources'])
                self.assertGreater(data['sources'][key]['recommended_kw'], 0)
                self.assertGreater(data['sources'][key]['annual_savings'], 0)

    def test_05b_save_multi_source_calculations(self):
        """Test saving Wind and Hydro Electric calculations"""
        email = self._login_test_user()
        user = User.query.filter_by(email=email).first()

        for src, details, kw in [
            ('Wind Energy', '1 Turbine(s) (6.0m)', 5.1),
            ('Hydro Electric', '3.44 kW Stream Potential', 1.7),
        ]:
            res = self.client.post(
                '/api/save-calculation',
                data=json.dumps({
                    'energy_source': src,
                    'source_details': details,
                    'monthly_bill': 150,
                    'monthly_kwh': 938,
                    'tariff_rate': 0.16,
                    'recommended_kw': kw,
                    'monthly_savings': 138,
                    'annual_savings': 1656,
                    'annual_co2_saved_tons': 7.9,
                    'trees_equivalent': 363,
                    'payback_years': 4.2,
                }),
                content_type='application/json'
            )
            self.assertEqual(res.status_code, 200)
            data = json.loads(res.data)
            self.assertTrue(data['success'])

        saved = SavedCalculation.query.filter_by(user_id=user.id).all()
        sources_saved = {c.energy_source for c in saved}
        self.assertIn('Wind Energy', sources_saved)
        self.assertIn('Hydro Electric', sources_saved)

    def test_05c_solar_house_power_and_cost_comparison(self):
        """Test house solar power calculations and cost vs usage comparison in INR"""
        self._login_test_user()
        payload = {
            'energy_source': 'solar',
            'monthly_bill': 3000,
            'tariff_rate': 7.50,
            'roof_area': 500,
            'sunlight_hours': 5.0,
            'panel_wattage': 400,
            'offset_percentage': 100
        }
        res = self.client.post(
            '/api/calculate-savings',
            data=json.dumps(payload),
            content_type='application/json'
        )
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertTrue(data['success'])
        self.assertEqual(data['currency_symbol'], '₹')
        self.assertEqual(data['currency_code'], 'INR')

        # Check total solar power metrics per house
        self.assertGreater(data['panels_count'], 0)
        self.assertGreater(data['actual_built_kw'], 0)
        self.assertGreater(data['daily_solar_generation'], 0)
        self.assertGreater(data['monthly_solar_generation'], 0)
        self.assertGreater(data['annual_solar_generation'], 0)
        self.assertGreater(data['lifetime_solar_generation'], 0)
        self.assertGreater(data['solar_coverage_pct'], 0)

        # Check cost vs usage comparison metrics
        self.assertGreater(data['solar_lcoe_per_kwh'], 0)
        self.assertGreater(data['solar_cost_per_unit_savings_pct'], 0)
        self.assertGreater(data['monthly_savings'], 0)
        self.assertGreater(data['annual_savings'], 0)
        self.assertGreater(data['solar_subsidy'], 0)
        self.assertGreater(data['net_solar_cost'], 0)
        self.assertGreater(data['payback_years'], 0)

    def test_06_projects_catalog(self):
        """Test renewable energy projects list and filter"""
        self._login_test_user()
        res = self.client.get('/projects')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Community Renewable Energy Projects', res.data)
        self.assertIn(b'Sunny Heights Community Solar Farm', res.data)

    def test_07_project_detail(self):
        """Test project detail page"""
        self._login_test_user()
        res = self.client.get('/projects/1')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Sunny Heights Community Solar Farm', res.data)
        self.assertIn(b'Capacity', res.data)

    def test_08_dashboard_page_and_api(self):
        """Test dashboard route and stats API"""
        self._login_test_user()
        res = self.client.get('/dashboard')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Community Renewable Energy Dashboard', res.data)

        api_res = self.client.get('/api/dashboard/stats')
        self.assertEqual(api_res.status_code, 200)
        stats = json.loads(api_res.data)
        self.assertIn('sources', stats)
        self.assertIn('generation_by_source', stats)

    def test_09_community_forum(self):
        """Test community page loads"""
        self._login_test_user()
        res = self.client.get('/community')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Community Experiences', res.data)

    def test_10_contact_form(self):
        """Test contact form validation and submission"""
        self._login_test_user()
        res_get = self.client.get('/contact')
        self.assertEqual(res_get.status_code, 200)

        post_data = {
            'name': 'Test Citizen',
            'email': 'citizen@example.com',
            'subject': 'Solar Microgrid Inquiry',
            'category': 'Inquiry',
            'message': 'We are interested in installing a shared microgrid on our street.'
        }
        res_post = self.client.post('/contact', data=post_data, follow_redirects=True)
        self.assertEqual(res_post.status_code, 200)
        self.assertIn(b'Thank you! Your message and feedback have been successfully submitted', res_post.data)

        msg = FeedbackMessage.query.filter_by(email='citizen@example.com').first()
        self.assertIsNotNone(msg)
        self.assertEqual(msg.name, 'Test Citizen')

    def test_11_auth_flow(self):
        """Test user registration, login, profile view, and logout"""
        unique_email = f"pioneer_{int(time.time() * 1000)}@community.org"
        reg_data = {
            'name': 'Green Pioneer',
            'email': unique_email,
            'password': 'password123',
            'confirm_password': 'password123',
            'location': 'Seattle, WA',
            'energy_interest': 'Rooftop Solar & Efficiency'
        }
        reg_res = self.client.post('/register', data=reg_data, follow_redirects=True)
        self.assertEqual(reg_res.status_code, 200)
        self.assertIn(b'Welcome to the Community Renewable Energy Portal', reg_res.data)

        logout_res = self.client.get('/logout', follow_redirects=True)
        self.assertIn(b'You have been logged out securely', logout_res.data)
        self.assertIn(b'Member Log In', logout_res.data)

        login_data = {
            'email': unique_email,
            'password': 'password123'
        }
        login_res = self.client.post('/login', data=login_data, follow_redirects=True)
        self.assertIn(b'Welcome back, Green Pioneer', login_res.data)

        prof_res = self.client.get('/profile')
        self.assertEqual(prof_res.status_code, 200)
        self.assertIn(b'Green Pioneer', prof_res.data)

    def test_12_bescom_report_page(self):
        """Test per-house Solar vs. BESCOM power report page loads"""
        self._login_test_user()
        res = self.client.get('/bescom-report')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Solar Power vs. BESCOM Power Comparison Report', res.data)
        self.assertIn(b'BESCOM Grid Power vs. Proposed Rooftop Solar', res.data)
        self.assertIn(b'Formal Awareness &amp; Clean Energy Recommendation to BESCOM', res.data)

    def test_13_bescom_comparison_api(self):
        """Test per-house BESCOM comparison API endpoint"""
        self._login_test_user()
        payload = {
            'consumer_name': 'Aravind Resident',
            'house_no': 'Villa #18, Palm Meadows, Whitefield',
            'bescom_id': 'W4-902184',
            'sub_division': 'Whitefield Sub-Division, Bengaluru',
            'monthly_kwh': 400,
            'monthly_bill': 3200,
            'sanctioned_load_kw': 4.0,
            'roof_area': 500.0,
            'sunlight_hours': 4.8
        }
        res = self.client.post('/api/bescom-compare', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertTrue(data['success'])
        rep = data['report']
        self.assertGreater(rep['solar_kw'], 0)
        self.assertGreater(rep['monthly_savings'], 0)
        self.assertGreater(rep['annual_savings'], 0)
        self.assertGreater(rep['net_lifetime_savings'], 0)
        self.assertGreater(rep['trees_equivalent'], 0)
        self.assertGreaterEqual(len(rep['comparison_table']), 10)
        self.assertEqual(rep['house_no'], 'Villa #18, Palm Meadows, Whitefield')
        self.assertEqual(rep['bescom_id'], 'W4-902184')

    def test_14_bescom_proposal_submission(self):
        """Test per-house BESCOM awareness report and proposal submission"""
        email = self._login_test_user()
        user = User.query.filter_by(email=email).first()
        payload = {
            'consumer_name': 'Suresh Patel',
            'house_no': '#77, 5th Cross, Indiranagar',
            'bescom_id': 'E2-441029',
            'sub_division': 'Indiranagar Sub-Division, Bengaluru',
            'monthly_kwh': 350,
            'monthly_bill': 2800,
            'sanctioned_load_kw': 3.0,
            'roof_area': 400.0,
            'sunlight_hours': 4.8
        }
        res = self.client.post('/api/bescom-report/submit', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertTrue(data['success'])
        self.assertTrue(data['tracking_id'].startswith('BESCOM-KA-'))

        # Verify feedback proposal saved
        msg = FeedbackMessage.query.filter_by(category='BESCOM Solar Awareness Proposal').first()
        self.assertIsNotNone(msg)
        self.assertIn('#77, 5th Cross, Indiranagar', msg.message)
        self.assertIn('E2-441029', msg.message)

        # Verify saved calculation saved with BESCOM tag
        calc = SavedCalculation.query.filter_by(user_id=user.id, energy_source='Solar (BESCOM)').first()
        self.assertIsNotNone(calc)
        self.assertGreater(calc.annual_savings, 0)


if __name__ == '__main__':
    unittest.main()
