-- =====================================================================
--  SAMPLE DATA
-- =====================================================================
SET search_path TO autorepair, public;

INSERT INTO customer (name, phone, email) VALUES
('Ahmet Yılmaz', '05321234567', 'ahmet@example.com'),
('Ayşe Demir',   '05439876543', 'ayse@example.com'),
('Mehmet Kaya',  '05551112233', NULL);

INSERT INTO vehicle (plate_number, brand, model, production_year, customer_id) VALUES
('06 ABC 123', 'Renault',    'Clio',    2018, 1),
('06 XYZ 456', 'Fiat',       'Egea',    2021, 2),
('34 KLM 789', 'Volkswagen', 'Passat',  2015, 1),
('35 DEF 321', 'Toyota',     'Corolla', 2020, 3);

INSERT INTO mechanic (name, phone, specialization, hire_date) VALUES
('Hasan Usta',  '05301110000', 'Motor',    '2015-03-01'),
('Kemal Usta',  '05302220000', 'Elektrik', '2019-06-15'),
('Murat Usta',  '05303330000', 'Kaporta',  '2021-09-10');

INSERT INTO service (service_name, description, service_cost) VALUES
('Yağ Değişimi',     'Motor yağı ve filtre değişimi', 750.00),
('Fren Bakımı',      'Balata kontrol ve değişimi',     1200.00),
('Arıza Tespiti',    'Bilgisayarlı arıza tespiti',     500.00),
('Periyodik Bakım',  'Genel periyodik bakım',          2500.00);

INSERT INTO spare_part (part_name, brand, stock_quantity, unit_price) VALUES
('Motor Yağı 5W-30 (1L)', 'Castrol', 100, 350.00),
('Yağ Filtresi',          'Bosch',    40, 220.00),
('Fren Balatası (Ön)',    'Brembo',   20, 1450.00),
('Akü 60Ah',              'Varta',    10, 3200.00);

INSERT INTO repair (repair_date, description, status, vehicle_id, mechanic_id) VALUES
('2026-11-10', 'Yağ değişimi ve fren bakımı', 'completed',   1, 1),
('2026-11-18', 'Akü değişimi, arıza tespiti', 'in_progress', 2, 2),
('2026-11-24', 'Periyodik bakım',             'pending',     4, 1);

-- service_price / unit_price verilmezse katalog fiyatı otomatik gelir
INSERT INTO repair_service (repair_id, service_id, service_price) VALUES
(1, 1, NULL), (1, 2, NULL),
(2, 3, NULL),
(3, 4, 2300.00);   -- indirimli fiyat örneği

INSERT INTO repair_part (repair_id, part_id, quantity, unit_price) VALUES
(1, 1, 4, NULL), (1, 2, 1, NULL), (1, 3, 1, NULL),
(2, 4, 1, NULL);

INSERT INTO payment (payment_date, amount, method, repair_id) VALUES
('2026-11-10', 3000.00, 'credit_card', 1),
('2026-11-12', 2020.00, 'cash',        1),
('2026-11-18', 1000.00, 'bank_transfer', 2);

-- Test users (passwords are stored as bcrypt hashes)
INSERT INTO app_user (username, password_hash, role) VALUES
('admin', crypt('admin123', gen_salt('bf')), 'admin'),
('staff', crypt('staff123', gen_salt('bf')), 'staff');
