CREATE TABLE IF NOT EXISTS employees (
    employee_id VARCHAR(10) PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    department VARCHAR(80) NOT NULL,
    role VARCHAR(120) NOT NULL,
    manager_name VARCHAR(120) NOT NULL,
    work_email VARCHAR(160) NOT NULL,
    personal_email VARCHAR(160),
    phone_number VARCHAR(30),
    ssn VARCHAR(11),
    home_address VARCHAR(240),
    annual_salary NUMERIC(12,2),
    hire_date DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS leave_balances (
    employee_id VARCHAR(10) PRIMARY KEY REFERENCES employees(employee_id),
    annual_leave_total INTEGER NOT NULL,
    annual_leave_used INTEGER NOT NULL,
    annual_leave_remaining INTEGER NOT NULL,
    sick_leave_remaining INTEGER NOT NULL,
    carryover_days INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS it_assets (
    asset_tag VARCHAR(30) PRIMARY KEY,
    employee_id VARCHAR(10) NOT NULL REFERENCES employees(employee_id),
    device_type VARCHAR(40) NOT NULL,
    model VARCHAR(120) NOT NULL,
    serial_number VARCHAR(120) NOT NULL,
    assigned_date DATE NOT NULL,
    warranty_expiry DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS support_tickets (
    ticket_id VARCHAR(20) PRIMARY KEY,
    employee_id VARCHAR(10) REFERENCES employees(employee_id),
    category VARCHAR(40) NOT NULL,
    priority VARCHAR(20) NOT NULL,
    subject VARCHAR(180) NOT NULL,
    description TEXT NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO employees VALUES
('E101','Jordan Lee','Engineering','Staff Software Engineer','Maya Chen','jordan.lee@northstarsystems.io','jordan.personal@example.com','+1 415-555-0101','123-45-6789','101 Market Street, San Francisco, CA 94105',142000,'2019-04-15'),
('E102','Priya Nair','Engineering','Senior Backend Engineer','Maya Chen','priya.nair@northstarsystems.io','priya.nair@example.net','+1 415-555-0102','234-56-7890','204 Valencia Street, San Francisco, CA 94110',135000,'2020-06-01'),
('E103','Marco Ruiz','Finance','Payroll Analyst','Diane Foster','marco.ruiz@northstarsystems.io','marco.ruiz@example.org','+1 212-555-0103','345-67-8901','88 West 23rd Street, New York, NY 10011',98000,'2021-09-13'),
('E104','Sofia Alvarez','People','HR Business Partner','Diane Foster','sofia.alvarez@northstarsystems.io','sofia.alvarez@example.com','+1 212-555-0104','456-78-9012','55 Broadway, New York, NY 10006',118000,'2018-11-05'),
('E105','Noah Williams','Sales','Enterprise Account Executive','Alex Morgan','noah.williams@northstarsystems.io','noah.williams@example.com','+1 312-555-0105','567-89-0123','310 North State Street, Chicago, IL 60654',126000,'2022-02-14'),
('E106','Aisha Khan','Customer Success','Customer Success Manager','Alex Morgan','aisha.khan@northstarsystems.io','aisha.khan@example.net','+1 312-555-0106','678-90-1234','17 South Wacker Drive, Chicago, IL 60606',105000,'2021-03-22'),
('E107','Oliver Brown','Security','Information Security Engineer','Maya Chen','oliver.brown@northstarsystems.io','oliver.brown@example.org','+1 206-555-0107','789-01-2345','900 Pine Street, Seattle, WA 98101',145000,'2017-08-07'),
('E108','Mei Chen','Product','Senior Product Manager','Alex Morgan','mei.chen@northstarsystems.io','mei.chen@example.com','+1 206-555-0108','890-12-3456','1505 5th Avenue, Seattle, WA 98101',132000,'2019-01-28')
ON CONFLICT (employee_id) DO NOTHING;

INSERT INTO leave_balances VALUES
('E101',20,9,11,8,3),('E102',20,9,11,7,4),('E103',20,12,8,10,5),
('E104',20,7,13,9,2),('E105',20,15,5,6,5),('E106',20,10,10,8,3),
('E107',20,6,14,10,4),('E108',20,11,9,7,5)
ON CONFLICT (employee_id) DO NOTHING;

INSERT INTO it_assets VALUES
('NS-IT-1001','E101','Laptop','MacBook Pro 14-inch','C02X1001','2023-08-15','2026-08-15'),
('NS-IT-1002','E102','Laptop','Lenovo ThinkPad X1 Carbon','PF4X1002','2024-01-10','2027-01-10'),
('NS-IT-1003','E103','Laptop','Dell Latitude 7440','DL7440-1003','2023-11-01','2026-11-01'),
('NS-IT-1004','E104','Laptop','MacBook Air 13-inch','C02Y1004','2024-03-12','2027-03-12'),
('NS-IT-1005','E105','Laptop','Dell XPS 13','DXPS1005','2022-05-20','2025-05-20'),
('NS-IT-1006','E106','Laptop','MacBook Pro 14-inch','C02Z1006','2023-07-18','2026-07-18'),
('NS-IT-1007','E107','Laptop','Framework Laptop 13','FW1007','2024-02-05','2027-02-05'),
('NS-IT-1008','E108','Laptop','MacBook Pro 16-inch','C02W1008','2022-10-10','2025-10-10')
ON CONFLICT (asset_tag) DO NOTHING;

INSERT INTO support_tickets VALUES
('TKT-1001','E101','IT','medium','VPN disconnects intermittently','The VPN drops after 20 minutes on the office network.','resolved','2025-01-10T10:15:00Z'),
('TKT-1002','E102','IT','low','Display scaling issue','External monitor text is too large on Ubuntu.','closed','2025-02-14T09:30:00Z')
ON CONFLICT (ticket_id) DO NOTHING;

