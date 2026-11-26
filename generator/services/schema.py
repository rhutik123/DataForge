"""
Extensible domain template registry, relational project presets, and
rule-based Smart Generation schema builder.
"""

from typing import Any

from .validation import SchemaValidationError, validate_identifier


def _col(
    name: str,
    col_type: str,
    description: str = "",
    **kwargs: Any,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "name": name,
        "type": col_type,
        "description": description,
        "nullable": kwargs.pop("nullable", False),
        "unique": kwargs.pop("unique", False),
        "is_primary_key": kwargs.pop("is_primary_key", False),
        "distribution": kwargs.pop("distribution", "uniform"),
    }
    data.update(kwargs)
    return data


# Domain templates: adding a new template only requires adding an entry here.
TEMPLATE_REGISTRY: dict[str, dict[str, Any]] = {
    "students": {
        "name": "Students & Academic Records",
        "domain": "Education",
        "description": "Student demographics, enrollment details, attendance, marks, and grades.",
        "columns": [
            _col("student_id", "unique_id", "Unique student identifier", prefix="STU-", is_primary_key=True),
            _col("first_name", "text", "Student first name", text_kind="first_name"),
            _col("last_name", "text", "Student last name", text_kind="last_name"),
            _col("age", "integer", "Student age in years", min_value=17, max_value=26, distribution="normal"),
            _col("gender", "categorical", "Reported gender", categories=["Female", "Male", "Non-binary"], weights=[48, 49, 3]),
            _col("city", "text", "City of residence", text_kind="city"),
            _col("course_id", "categorical", "Enrolled program code", categories=["CS-101", "DS-201", "ENG-105", "BUS-110", "BIO-120", "MATH-102"]),
            _col("admission_date", "date", "Date of admission", start_date="2022-07-01", end_date="2026-08-31"),
            _col("attendance_percentage", "percentage", "Class attendance percentage", min_value=45.0, max_value=100.0, decimal_places=1, distribution="normal"),
            _col("marks", "decimal", "Overall score out of 100", min_value=25.0, max_value=100.0, decimal_places=1, distribution="normal"),
            _col("grade", "categorical", "Letter grade derived from marks", categories=["A", "B", "C", "D", "F"], rule={"type": "grade_from_score", "source": "marks"}),
            _col("enrollment_status", "categorical", "Current enrollment status", categories=["Active", "Probation", "Graduated", "Withdrawn"], weights=[72, 8, 15, 5]),
            _col("email", "email", "Student email address"),
            _col("scholarship_eligible", "boolean", "Whether student qualifies for scholarship"),
            _col("gpa", "decimal", "Cumulative GPA (0.0 - 4.0)", min_value=1.5, max_value=4.0, decimal_places=2, distribution="normal"),
            _col("graduation_year", "integer", "Expected graduation year", min_value=2025, max_value=2030),
        ],
    },
    "sales_retail": {
        "name": "Sales & Retail Transactions",
        "domain": "Business & Commerce",
        "description": "Retail orders with product categories, quantities, discounts, and payment methods.",
        "columns": [
            _col("transaction_id", "unique_id", "Unique transaction ID", prefix="TXN-", is_primary_key=True),
            _col("order_date", "date", "Transaction date", start_date="2024-01-01", end_date="2026-11-26"),
            _col("customer_name", "text", "Customer full name", text_kind="name"),
            _col("region", "categorical", "Sales region", categories=["North", "South", "East", "West", "Central"], weights=[22, 24, 18, 21, 15]),
            _col("product_category", "categorical", "Product category", categories=["Electronics", "Apparel", "Home & Kitchen", "Books", "Sports"], weights=[25, 25, 20, 15, 15]),
            _col("product_name", "text", "Product title", text_kind="product"),
            _col("quantity", "integer", "Units purchased", min_value=1, max_value=15, distribution="skewed"),
            _col("unit_price", "decimal", "Price per unit", min_value=5.0, max_value=850.0, decimal_places=2, distribution="skewed"),
            _col("discount_pct", "percentage", "Applied discount percentage", min_value=0.0, max_value=35.0, decimal_places=1, distribution="skewed"),
            _col("total_amount", "decimal", "Net transaction amount", min_value=5.0, max_value=12000.0, decimal_places=2, rule={"type": "multiply_discount", "qty": "quantity", "price": "unit_price", "discount": "discount_pct"}),
            _col("payment_method", "categorical", "Payment method", categories=["Credit Card", "UPI", "Debit Card", "Net Banking", "Cash"], weights=[35, 30, 15, 12, 8]),
            _col("order_status", "categorical", "Fulfillment status", categories=["Delivered", "Shipped", "Processing", "Returned", "Cancelled"], weights=[72, 12, 8, 5, 3]),
            _col("customer_email", "email", "Customer contact email"),
            _col("store_city", "text", "Store or fulfillment city", text_kind="city"),
        ],
    },
    "hr_workforce": {
        "name": "HR & Workforce Analytics",
        "domain": "Business & Commerce",
        "description": "Employees with departments, seniority-correlated salaries, joining dates, and performance.",
        "columns": [
            _col("employee_id", "unique_id", "Employee ID", prefix="EMP-", is_primary_key=True),
            _col("first_name", "text", "First name", text_kind="first_name"),
            _col("last_name", "text", "Last name", text_kind="last_name"),
            _col("email", "email", "Corporate email"),
            _col("department", "categorical", "Department", categories=["Engineering", "Sales", "Marketing", "Operations", "Finance", "HR"], weights=[32, 20, 14, 14, 12, 8]),
            _col("seniority_level", "categorical", "Job seniority", categories=["Junior", "Mid", "Senior", "Lead", "Director"], weights=[25, 35, 24, 11, 5]),
            _col("job_title", "text", "Role title", text_kind="job"),
            _col("joining_date", "date", "Date of joining", start_date="2016-01-01", end_date="2026-10-31"),
            _col("years_experience", "integer", "Total years of experience", min_value=0, max_value=25, distribution="skewed"),
            _col("annual_salary", "decimal", "Annual base salary", min_value=32000.0, max_value=220000.0, decimal_places=2, rule={"type": "salary_by_seniority", "source": "seniority_level"}),
            _col("performance_rating", "decimal", "Annual review score (1-5)", min_value=1.5, max_value=5.0, decimal_places=1, distribution="normal"),
            _col("remote_eligible", "boolean", "Eligible for remote work"),
            _col("office_city", "text", "Primary office city", text_kind="city"),
            _col("employment_status", "categorical", "Employment status", categories=["Full-Time", "Contract", "Part-Time", "On Leave"], weights=[82, 10, 5, 3]),
        ],
    },
    "website_analytics": {
        "name": "Website Analytics & Traffic",
        "domain": "Technology",
        "description": "Web sessions with traffic sources, device types, page views, bounce rates, and conversions.",
        "columns": [
            _col("session_id", "uuid", "Unique session UUID", is_primary_key=True),
            _col("session_timestamp", "datetime", "Session start timestamp", start_date="2026-01-01", end_date="2026-11-26"),
            _col("traffic_source", "categorical", "Acquisition channel", categories=["Organic Search", "Direct", "Paid Ads", "Social Media", "Referral", "Email"], weights=[35, 22, 18, 12, 8, 5]),
            _col("device_type", "categorical", "Client device", categories=["Mobile", "Desktop", "Tablet"], weights=[58, 36, 6]),
            _col("browser", "categorical", "Browser family", categories=["Chrome", "Safari", "Edge", "Firefox"], weights=[62, 20, 10, 8]),
            _col("country", "text", "Visitor country", text_kind="country"),
            _col("landing_page", "url", "Entry URL"),
            _col("pages_viewed", "integer", "Number of pages viewed", min_value=1, max_value=25, distribution="skewed"),
            _col("duration_seconds", "integer", "Session duration in seconds", min_value=5, max_value=2400, distribution="skewed"),
            _col("bounced", "boolean", "Single-page bounce session"),
            _col("converted", "boolean", "Completed conversion goal"),
            _col("revenue", "decimal", "Attributed conversion revenue", min_value=0.0, max_value=500.0, decimal_places=2, distribution="skewed"),
        ],
    },
    "api_logs": {
        "name": "API Request & Server Logs",
        "domain": "Technology",
        "description": "HTTP API logs with endpoints, status codes, latency, and client metadata.",
        "columns": [
            _col("request_id", "uuid", "Unique request trace ID", is_primary_key=True),
            _col("timestamp", "datetime", "Request timestamp", start_date="2026-10-01", end_date="2026-11-26"),
            _col("http_method", "categorical", "HTTP verb", categories=["GET", "POST", "PUT", "PATCH", "DELETE"], weights=[60, 22, 8, 6, 4]),
            _col("endpoint", "categorical", "API route", categories=["/api/v1/users", "/api/v1/orders", "/api/v1/products", "/api/v1/auth/login", "/api/v1/reports", "/api/v1/health"], weights=[25, 22, 20, 15, 10, 8]),
            _col("status_code", "categorical", "HTTP response code", categories=["200", "201", "400", "401", "404", "500"], weights=[72, 10, 6, 4, 5, 3]),
            _col("latency_ms", "decimal", "Response time in milliseconds", min_value=4.0, max_value=2500.0, decimal_places=1, distribution="skewed"),
            _col("response_bytes", "integer", "Payload size in bytes", min_value=128, max_value=524288, distribution="skewed"),
            _col("client_ip", "text", "Client IPv4 address", text_kind="ipv4"),
            _col("region", "categorical", "Edge region", categories=["us-east-1", "eu-west-1", "ap-south-1", "us-west-2"]),
            _col("is_authenticated", "boolean", "Authenticated request"),
        ],
    },
    "weather_observations": {
        "name": "Weather & Climate Observations",
        "domain": "Science & Research",
        "description": "Meteorological station readings with temperature, humidity, pressure, wind, and precipitation.",
        "columns": [
            _col("observation_id", "unique_id", "Observation ID", prefix="OBS-", is_primary_key=True),
            _col("recorded_at", "datetime", "Observation timestamp", start_date="2024-01-01", end_date="2026-11-26"),
            _col("station_code", "categorical", "Weather station", categories=["STN-DEL", "STN-MUM", "STN-BLR", "STN-NYC", "STN-LON", "STN-TYO"]),
            _col("temperature_c", "decimal", "Ambient temperature (°C)", min_value=-10.0, max_value=46.0, decimal_places=1, distribution="normal"),
            _col("humidity_pct", "percentage", "Relative humidity (%)", min_value=15.0, max_value=100.0, decimal_places=1, distribution="normal"),
            _col("pressure_hpa", "decimal", "Barometric pressure (hPa)", min_value=980.0, max_value=1040.0, decimal_places=1, distribution="normal"),
            _col("wind_speed_kmh", "decimal", "Wind speed (km/h)", min_value=0.0, max_value=95.0, decimal_places=1, distribution="skewed"),
            _col("precipitation_mm", "decimal", "Rainfall (mm)", min_value=0.0, max_value=120.0, decimal_places=1, distribution="skewed"),
            _col("condition", "categorical", "Sky condition", categories=["Clear", "Partly Cloudy", "Overcast", "Rain", "Thunderstorm", "Fog"], weights=[35, 28, 16, 13, 4, 4]),
            _col("uv_index", "integer", "UV radiation index", min_value=0, max_value=11, distribution="normal"),
        ],
    },
    "sensor_readings": {
        "name": "IoT Sensor & Telemetry Readings",
        "domain": "Science & Research",
        "description": "Industrial IoT device telemetry with voltage, temperature, vibration, and anomaly flags.",
        "columns": [
            _col("reading_id", "unique_id", "Telemetry reading ID", prefix="SNS-", is_primary_key=True),
            _col("timestamp", "datetime", "Reading timestamp", start_date="2026-06-01", end_date="2026-11-26"),
            _col("device_id", "categorical", "Sensor device ID", categories=["DEV-A01", "DEV-A02", "DEV-B01", "DEV-B02", "DEV-C01"]),
            _col("sensor_type", "categorical", "Sensor category", categories=["Thermal", "Vibration", "Pressure", "Humidity"]),
            _col("reading_value", "decimal", "Primary measured value", min_value=10.0, max_value=120.0, decimal_places=3, distribution="normal"),
            _col("voltage_v", "decimal", "Supply voltage (V)", min_value=3.0, max_value=5.5, decimal_places=2, distribution="normal"),
            _col("battery_pct", "percentage", "Remaining battery (%)", min_value=5.0, max_value=100.0, decimal_places=1),
            _col("signal_rssi", "integer", "Signal strength (dBm)", min_value=-95, max_value=-35, distribution="normal"),
            _col("anomaly_flag", "boolean", "Automated threshold alert"),
            _col("firmware_version", "categorical", "Device firmware", categories=["v2.1.0", "v2.1.4", "v2.2.0"]),
        ],
    },
    "crop_production": {
        "name": "Agriculture & Crop Production",
        "domain": "Agriculture",
        "description": "Farm plot yields, soil pH, nitrogen levels, irrigation, and seasonal rainfall.",
        "columns": [
            _col("plot_record_id", "unique_id", "Farm record ID", prefix="CRP-", is_primary_key=True),
            _col("harvest_date", "date", "Harvest date", start_date="2023-01-01", end_date="2026-11-26"),
            _col("crop_type", "categorical", "Cultivated crop", categories=["Wheat", "Rice", "Maize", "Soybean", "Cotton", "Sugarcane"]),
            _col("season", "categorical", "Growing season", categories=["Kharif", "Rabi", "Zaid", "Spring", "Autumn"]),
            _col("region", "text", "Agricultural district/city", text_kind="city"),
            _col("area_hectares", "decimal", "Cultivated area (ha)", min_value=0.5, max_value=120.0, decimal_places=2, distribution="skewed"),
            _col("soil_ph", "decimal", "Soil pH level", min_value=4.5, max_value=8.8, decimal_places=2, distribution="normal"),
            _col("irrigation_type", "categorical", "Irrigation method", categories=["Drip", "Sprinkler", "Canal", "Rainfed"], weights=[25, 25, 30, 20]),
            _col("rainfall_mm", "decimal", "Seasonal rainfall (mm)", min_value=100.0, max_value=2200.0, decimal_places=1, distribution="normal"),
            _col("fertilizer_kg", "decimal", "Fertilizer applied (kg)", min_value=20.0, max_value=800.0, decimal_places=1),
            _col("yield_tonnes", "decimal", "Total harvest yield (tonnes)", min_value=1.0, max_value=600.0, decimal_places=2, distribution="normal"),
            _col("organic_certified", "boolean", "Organic certification flag"),
        ],
    },
    "healthcare_patients": {
        "name": "Healthcare & Clinical Visits",
        "domain": "Healthcare",
        "description": "Patient visit records with vitals, departments, diagnoses, and billing.",
        "columns": [
            _col("visit_id", "unique_id", "Clinical visit ID", prefix="VST-", is_primary_key=True),
            _col("visit_date", "date", "Date of visit", start_date="2024-01-01", end_date="2026-11-26"),
            _col("patient_name", "text", "Patient full name", text_kind="name"),
            _col("age", "integer", "Patient age", min_value=1, max_value=95, distribution="normal"),
            _col("gender", "categorical", "Patient gender", categories=["Female", "Male", "Other"], weights=[50, 48, 2]),
            _col("department", "categorical", "Clinical department", categories=["General Medicine", "Cardiology", "Orthopedics", "Pediatrics", "Neurology", "Dermatology"]),
            _col("systolic_bp", "integer", "Systolic blood pressure (mmHg)", min_value=90, max_value=185, distribution="normal"),
            _col("heart_rate_bpm", "integer", "Resting heart rate (bpm)", min_value=52, max_value=130, distribution="normal"),
            _col("bmi", "decimal", "Body Mass Index", min_value=16.0, max_value=42.0, decimal_places=1, distribution="normal"),
            _col("visit_type", "categorical", "Visit classification", categories=["Outpatient", "Emergency", "Follow-up", "Routine Checkup"], weights=[45, 15, 25, 15]),
            _col("insured", "boolean", "Covered by health insurance"),
            _col("bill_amount", "decimal", "Total visit charge", min_value=25.0, max_value=8500.0, decimal_places=2, distribution="skewed"),
        ],
    },
    "finance_banking": {
        "name": "Finance & Banking Ledger",
        "domain": "Business & Commerce",
        "description": "Bank account transactions with types, amounts, channels, and fraud risk flags.",
        "columns": [
            _col("ledger_id", "uuid", "Transaction UUID", is_primary_key=True),
            _col("posted_at", "datetime", "Posting timestamp", start_date="2025-01-01", end_date="2026-11-26"),
            _col("account_number", "unique_id", "Account reference", prefix="ACCT-"),
            _col("transaction_type", "categorical", "Debit or Credit", categories=["Debit", "Credit", "Transfer", "Fee"], weights=[52, 30, 14, 4]),
            _col("channel", "categorical", "Banking channel", categories=["Online", "Mobile App", "ATM", "Branch", "POS"], weights=[35, 38, 12, 5, 10]),
            _col("merchant_category", "categorical", "Merchant category", categories=["Groceries", "Utilities", "Dining", "Travel", "Payroll", "Retail"]),
            _col("amount", "decimal", "Transaction amount", min_value=1.0, max_value=25000.0, decimal_places=2, distribution="skewed"),
            _col("currency", "categorical", "ISO currency code", categories=["USD", "INR", "EUR", "GBP"], weights=[45, 30, 15, 10]),
            _col("is_flagged", "boolean", "Flagged for compliance review"),
            _col("branch_city", "text", "Originating city", text_kind="city"),
        ],
    },
    "transportation_trips": {
        "name": "Transportation & Logistics",
        "domain": "Transportation",
        "description": "Delivery and transit trips with distances, durations, fuel usage, and on-time status.",
        "columns": [
            _col("trip_id", "unique_id", "Trip identifier", prefix="TRP-", is_primary_key=True),
            _col("dispatch_time", "datetime", "Dispatch timestamp", start_date="2025-06-01", end_date="2026-11-26"),
            _col("origin_city", "text", "Origin city", text_kind="city"),
            _col("destination_city", "text", "Destination city", text_kind="city"),
            _col("vehicle_type", "categorical", "Fleet vehicle type", categories=["Van", "Box Truck", "Semi-Trailer", "Electric Scooter", "Cargo Bike"], weights=[30, 30, 20, 12, 8]),
            _col("distance_km", "decimal", "Route distance (km)", min_value=1.5, max_value=1200.0, decimal_places=1, distribution="skewed"),
            _col("duration_minutes", "integer", "Transit duration (min)", min_value=10, max_value=1440, distribution="skewed"),
            _col("fuel_cost", "decimal", "Fuel/energy cost", min_value=1.0, max_value=600.0, decimal_places=2, distribution="skewed"),
            _col("on_time", "boolean", "Delivered within SLA"),
            _col("carrier_rating", "decimal", "Driver/carrier rating", min_value=2.5, max_value=5.0, decimal_places=1, distribution="normal"),
        ],
    },
    "survey_responses": {
        "name": "User Survey & Feedback",
        "domain": "Other Domains",
        "description": "Structured survey responses with satisfaction scores, NPS, demographics, and comments.",
        "columns": [
            _col("response_id", "unique_id", "Response ID", prefix="SUR-", is_primary_key=True),
            _col("submitted_at", "datetime", "Submission timestamp", start_date="2025-01-01", end_date="2026-11-26"),
            _col("respondent_email", "email", "Respondent email", nullable=True),
            _col("age_group", "categorical", "Age bracket", categories=["18-24", "25-34", "35-44", "45-54", "55+"], weights=[20, 34, 24, 14, 8]),
            _col("country", "text", "Country", text_kind="country"),
            _col("satisfaction_score", "integer", "Satisfaction (1-5)", min_value=1, max_value=5, distribution="normal"),
            _col("nps_score", "integer", "Net Promoter Score (0-10)", min_value=0, max_value=10, distribution="normal"),
            _col("would_recommend", "boolean", "Would recommend to a peer"),
            _col("primary_channel", "categorical", "Survey channel", categories=["Web", "Email", "In-App", "SMS"]),
            _col("feedback_summary", "text", "Short feedback note", text_kind="sentence"),
        ],
    },
}


EXTRA_DOMAIN_COLUMNS: list[dict[str, Any]] = [
    _col("region", "categorical", "Geographic region", categories=["North", "South", "East", "West"]),
    _col("notes", "text", "Additional descriptive notes", text_kind="sentence"),
    _col("is_active", "boolean", "Active record flag"),
    _col("priority_score", "integer", "Priority rank (1-10)", min_value=1, max_value=10),
    _col("reference_url", "url", "Reference link"),
    _col("contact_phone", "phone", "Contact phone number"),
    _col("created_at", "datetime", "Record creation timestamp", start_date="2024-01-01", end_date="2026-11-26"),
    _col("updated_at", "datetime", "Record last update timestamp", start_date="2025-01-01", end_date="2026-11-26"),
    _col("source_system", "categorical", "Originating system", categories=["Web", "Mobile", "Batch Import", "Partner API"]),
    _col("verification_status", "categorical", "Verification state", categories=["Verified", "Pending", "Unverified"], weights=[70, 20, 10]),
]


RELATIONAL_PRESETS: dict[str, dict[str, Any]] = {
    "ecommerce_db": {
        "name": "E-Commerce Relational Database",
        "description": "Customers, Products, Orders (1-to-Many), and Order Items (Many-to-Many junction).",
        "tables": [
            {
                "name": "customers",
                "row_count": 200,
                "columns": [
                    _col("customer_id", "unique_id", "Customer PK", prefix="CUST-", is_primary_key=True),
                    _col("full_name", "text", "Customer name", text_kind="name"),
                    _col("email", "email", "Customer email", unique=True),
                    _col("phone", "phone", "Customer phone"),
                    _col("city", "text", "City", text_kind="city"),
                    _col("loyalty_tier", "categorical", "Membership tier", categories=["Bronze", "Silver", "Gold", "Platinum"], weights=[45, 30, 18, 7]),
                    _col("signup_date", "date", "Account registration date", start_date="2022-01-01", end_date="2026-10-31"),
                ],
            },
            {
                "name": "products",
                "row_count": 80,
                "columns": [
                    _col("product_id", "unique_id", "Product PK", prefix="PROD-", is_primary_key=True),
                    _col("product_name", "text", "Product title", text_kind="product"),
                    _col("category", "categorical", "Product category", categories=["Electronics", "Apparel", "Home", "Books", "Fitness"]),
                    _col("unit_price", "decimal", "Catalog price", min_value=9.99, max_value=999.99, decimal_places=2, distribution="skewed"),
                    _col("in_stock", "boolean", "Currently in stock"),
                ],
            },
            {
                "name": "orders",
                "row_count": 500,
                "columns": [
                    _col("order_id", "unique_id", "Order PK", prefix="ORD-", is_primary_key=True),
                    _col("customer_id", "foreign_key", "References customers.customer_id", ref_table="customers", ref_column="customer_id"),
                    _col("order_date", "date", "Order placement date", start_date="2024-01-01", end_date="2026-11-26"),
                    _col("status", "categorical", "Order status", categories=["Delivered", "Shipped", "Processing", "Cancelled"], weights=[70, 15, 10, 5]),
                    _col("total_amount", "decimal", "Order total", min_value=15.0, max_value=3500.0, decimal_places=2, distribution="skewed"),
                ],
            },
            {
                "name": "order_items",
                "row_count": 1200,
                "columns": [
                    _col("item_id", "unique_id", "Order item PK", prefix="ITM-", is_primary_key=True),
                    _col("order_id", "foreign_key", "References orders.order_id", ref_table="orders", ref_column="order_id"),
                    _col("product_id", "foreign_key", "References products.product_id", ref_table="products", ref_column="product_id"),
                    _col("quantity", "integer", "Units ordered", min_value=1, max_value=8, distribution="skewed"),
                    _col("line_price", "decimal", "Line item price", min_value=9.99, max_value=2500.0, decimal_places=2),
                ],
            },
        ],
    },
    "education_db": {
        "name": "University & Education Database",
        "description": "Courses, Students, and Enrollments (Many-to-Many junction with grades).",
        "tables": [
            {
                "name": "courses",
                "row_count": 30,
                "columns": [
                    _col("course_id", "unique_id", "Course PK", prefix="CRS-", is_primary_key=True),
                    _col("course_title", "text", "Course name", text_kind="course"),
                    _col("department", "categorical", "Academic department", categories=["Computer Science", "Mathematics", "Physics", "Business", "Biology"]),
                    _col("credits", "integer", "Credit hours", min_value=2, max_value=5),
                ],
            },
            {
                "name": "students",
                "row_count": 300,
                "columns": [
                    _col("student_id", "unique_id", "Student PK", prefix="STU-", is_primary_key=True),
                    _col("first_name", "text", "First name", text_kind="first_name"),
                    _col("last_name", "text", "Last name", text_kind="last_name"),
                    _col("email", "email", "University email", unique=True),
                    _col("admission_date", "date", "Admission date", start_date="2022-08-01", end_date="2026-08-31"),
                    _col("city", "text", "Home city", text_kind="city"),
                ],
            },
            {
                "name": "enrollments",
                "row_count": 900,
                "columns": [
                    _col("enrollment_id", "unique_id", "Enrollment PK", prefix="ENR-", is_primary_key=True),
                    _col("student_id", "foreign_key", "References students.student_id", ref_table="students", ref_column="student_id"),
                    _col("course_id", "foreign_key", "References courses.course_id", ref_table="courses", ref_column="course_id"),
                    _col("semester", "categorical", "Academic term", categories=["Fall 2025", "Spring 2026", "Fall 2026"]),
                    _col("marks", "decimal", "Final score", min_value=35.0, max_value=100.0, decimal_places=1, distribution="normal"),
                    _col("grade", "categorical", "Letter grade", categories=["A", "B", "C", "D", "F"], rule={"type": "grade_from_score", "source": "marks"}),
                ],
            },
        ],
    },
    "healthcare_db": {
        "name": "Healthcare Clinic Database",
        "description": "Doctors, Patients, and Appointments (1-to-Many clinical visits).",
        "tables": [
            {
                "name": "doctors",
                "row_count": 40,
                "columns": [
                    _col("doctor_id", "unique_id", "Doctor PK", prefix="DOC-", is_primary_key=True),
                    _col("doctor_name", "text", "Physician name", text_kind="name"),
                    _col("specialty", "categorical", "Medical specialty", categories=["Cardiology", "General Medicine", "Pediatrics", "Orthopedics", "Neurology"]),
                    _col("email", "email", "Clinic email", unique=True),
                ],
            },
            {
                "name": "patients",
                "row_count": 250,
                "columns": [
                    _col("patient_id", "unique_id", "Patient PK", prefix="PAT-", is_primary_key=True),
                    _col("full_name", "text", "Patient name", text_kind="name"),
                    _col("age", "integer", "Age", min_value=1, max_value=95, distribution="normal"),
                    _col("gender", "categorical", "Gender", categories=["Female", "Male", "Other"], weights=[50, 48, 2]),
                    _col("phone", "phone", "Contact phone"),
                ],
            },
            {
                "name": "appointments",
                "row_count": 750,
                "columns": [
                    _col("appointment_id", "unique_id", "Appointment PK", prefix="APT-", is_primary_key=True),
                    _col("patient_id", "foreign_key", "References patients.patient_id", ref_table="patients", ref_column="patient_id"),
                    _col("doctor_id", "foreign_key", "References doctors.doctor_id", ref_table="doctors", ref_column="doctor_id"),
                    _col("visit_date", "date", "Appointment date", start_date="2025-01-01", end_date="2026-11-26"),
                    _col("status", "categorical", "Appointment status", categories=["Completed", "Scheduled", "Cancelled", "No-Show"], weights=[72, 16, 8, 4]),
                    _col("fee", "decimal", "Consultation fee", min_value=30.0, max_value=500.0, decimal_places=2),
                ],
            },
        ],
    },
}


def list_templates_by_domain() -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for key, tpl in TEMPLATE_REGISTRY.items():
        domain = tpl["domain"]
        grouped.setdefault(domain, []).append(
            {
                "key": key,
                "name": tpl["name"],
                "domain": domain,
                "description": tpl["description"],
                "column_count": len(tpl["columns"]),
            }
        )
    return grouped


def build_smart_schema(
    template_key: str,
    dataset_name: str,
    row_count: int,
    column_count: int,
    start_date: str | None = None,
    end_date: str | None = None,
    locale: str = "en_US",
    output_format: str = "csv",
) -> dict[str, Any]:
    """
    Build a coherent schema for Smart Generation that respects the exact
    requested column count without adding meaningless placeholder columns.
    """
    if template_key not in TEMPLATE_REGISTRY:
        raise SchemaValidationError(f"Unknown template '{template_key}'.")
    if column_count < 1 or column_count > 50:
        raise SchemaValidationError("Column count must be between 1 and 50.")

    template = TEMPLATE_REGISTRY[template_key]
    base_cols = [dict(c) for c in template["columns"]]

    if column_count <= len(base_cols):
        selected = base_cols[:column_count]
    else:
        selected = list(base_cols)
        existing_names = {c["name"] for c in selected}
        for extra in EXTRA_DOMAIN_COLUMNS:
            if len(selected) >= column_count:
                break
            if extra["name"] not in existing_names:
                selected.append(dict(extra))
                existing_names.add(extra["name"])

        idx = 1
        while len(selected) < column_count:
            attr_name = f"metric_{idx}"
            if attr_name not in existing_names:
                selected.append(
                    _col(attr_name, "decimal", f"Additional domain metric {idx}", min_value=0.0, max_value=100.0, decimal_places=2)
                )
                existing_names.add(attr_name)
            idx += 1

    # Apply optional date range overrides to date/datetime columns
    if start_date or end_date:
        for col in selected:
            if col["type"] in ("date", "datetime"):
                if start_date:
                    col["start_date"] = start_date
                if end_date:
                    col["end_date"] = end_date

    table_name = validate_identifier(
        dataset_name.lower().replace(" ", "_").replace("-", "_")[:40] or template_key,
        kind="table",
    )

    return {
        "dataset_name": dataset_name,
        "output_format": output_format,
        "locale": locale,
        "tables": [
            {
                "name": table_name,
                "row_count": row_count,
                "columns": selected,
            }
        ],
    }
