-- =====================================================================
--  AutoRepair Database System - PostgreSQL Schema
--  ER diyagramından üretilmiştir.
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA public;
CREATE SCHEMA autorepair;
SET search_path TO autorepair, public;

-- ---------------------------------------------------------------------
-- 1) CUSTOMER
-- ---------------------------------------------------------------------
CREATE TABLE customer (
    customer_id   SERIAL        PRIMARY KEY,
    name          VARCHAR(100)  NOT NULL,
    phone         VARCHAR(20)   NOT NULL,
    email         VARCHAR(150)  UNIQUE
);

-- ---------------------------------------------------------------------
-- 2) VEHICLE   (Customer 1 --- N Vehicle : owns)
-- ---------------------------------------------------------------------
CREATE TABLE vehicle (
    vehicle_id       SERIAL       PRIMARY KEY,
    plate_number     VARCHAR(15)  NOT NULL UNIQUE,
    brand            VARCHAR(50)  NOT NULL,
    model            VARCHAR(50)  NOT NULL,
    production_year  SMALLINT     CHECK (production_year BETWEEN 1900 AND 2100),
    customer_id      INT          NOT NULL
        REFERENCES customer (customer_id) ON UPDATE CASCADE ON DELETE RESTRICT
);

-- ---------------------------------------------------------------------
-- 3) MECHANIC
-- ---------------------------------------------------------------------
CREATE TABLE mechanic (
    mechanic_id     SERIAL        PRIMARY KEY,
    name            VARCHAR(100)  NOT NULL,
    phone           VARCHAR(20),
    specialization  VARCHAR(100),
    hire_date       DATE          NOT NULL DEFAULT CURRENT_DATE
);

-- ---------------------------------------------------------------------
-- 4) REPAIR   (Vehicle 1 --- N Repair : has,  Mechanic 1 --- N Repair : assigned_to)
-- ---------------------------------------------------------------------
CREATE TABLE repair (
    repair_id    SERIAL         PRIMARY KEY,
    repair_date  DATE           NOT NULL DEFAULT CURRENT_DATE,
    description  TEXT,
    status       VARCHAR(20)    NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'in_progress', 'completed', 'cancelled')),
    total_cost   NUMERIC(12,2)  NOT NULL DEFAULT 0 CHECK (total_cost >= 0),
    vehicle_id   INT            NOT NULL
        REFERENCES vehicle (vehicle_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    mechanic_id  INT
        REFERENCES mechanic (mechanic_id) ON UPDATE CASCADE ON DELETE SET NULL
);

-- ---------------------------------------------------------------------
-- 5) PAYMENT   (Repair 1 --- N Payment : paid_for)
-- ---------------------------------------------------------------------
CREATE TABLE payment (
    payment_id    SERIAL         PRIMARY KEY,
    payment_date  DATE           NOT NULL DEFAULT CURRENT_DATE,
    amount        NUMERIC(12,2)  NOT NULL CHECK (amount > 0),
    method        VARCHAR(20)    NOT NULL
        CHECK (method IN ('cash', 'credit_card', 'debit_card', 'bank_transfer')),
    repair_id     INT            NOT NULL
        REFERENCES repair (repair_id) ON UPDATE CASCADE ON DELETE RESTRICT
);

-- ---------------------------------------------------------------------
-- 6) SERVICE
-- ---------------------------------------------------------------------
CREATE TABLE service (
    service_id    SERIAL         PRIMARY KEY,
    service_name  VARCHAR(100)   NOT NULL UNIQUE,
    description   TEXT,
    service_cost  NUMERIC(12,2)  NOT NULL CHECK (service_cost >= 0)
);

-- ---------------------------------------------------------------------
-- 7) SPARE_PART
-- ---------------------------------------------------------------------
CREATE TABLE spare_part (
    part_id         SERIAL         PRIMARY KEY,
    part_name       VARCHAR(100)   NOT NULL,
    brand           VARCHAR(50),
    stock_quantity  INT            NOT NULL DEFAULT 0 CHECK (stock_quantity >= 0),
    unit_price      NUMERIC(12,2)  NOT NULL CHECK (unit_price >= 0)
);

-- ---------------------------------------------------------------------
-- 8) REPAIR_SERVICE   (Repair M --- N Service : includes / refers_to)
--    service_price: hizmetin o tamirdeki fiyatı (o anki fiyatın kopyası)
-- ---------------------------------------------------------------------
CREATE TABLE repair_service (
    repair_id      INT            NOT NULL
        REFERENCES repair (repair_id) ON UPDATE CASCADE ON DELETE CASCADE,
    service_id     INT            NOT NULL
        REFERENCES service (service_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    service_price  NUMERIC(12,2)  NOT NULL CHECK (service_price >= 0),
    PRIMARY KEY (repair_id, service_id)
);

-- ---------------------------------------------------------------------
-- 9) REPAIR_PART   (Repair M --- N SparePart : uses / supplies)
--    unit_price: parçanın o tamirdeki birim fiyatı (o anki fiyatın kopyası)
-- ---------------------------------------------------------------------
CREATE TABLE repair_part (
    repair_id   INT            NOT NULL
        REFERENCES repair (repair_id) ON UPDATE CASCADE ON DELETE CASCADE,
    part_id     INT            NOT NULL
        REFERENCES spare_part (part_id) ON UPDATE CASCADE ON DELETE RESTRICT,
    quantity    INT            NOT NULL CHECK (quantity > 0),
    unit_price  NUMERIC(12,2)  NOT NULL CHECK (unit_price >= 0),
    PRIMARY KEY (repair_id, part_id)
);

-- ---------------------------------------------------------------------
-- İNDEKSLER (FK sütunları; PostgreSQL bunları otomatik oluşturmaz)
-- ---------------------------------------------------------------------
CREATE INDEX idx_vehicle_customer      ON vehicle (customer_id);
CREATE INDEX idx_repair_vehicle        ON repair (vehicle_id);
CREATE INDEX idx_repair_mechanic       ON repair (mechanic_id);
CREATE INDEX idx_payment_repair        ON payment (repair_id);
CREATE INDEX idx_repair_service_svc    ON repair_service (service_id);
CREATE INDEX idx_repair_part_part      ON repair_part (part_id);

-- ---------------------------------------------------------------------
-- TRIGGER 1: repair.total_cost otomatik hesaplanır
--   total_cost = SUM(service_price) + SUM(quantity * unit_price)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_recalc_repair_total(p_repair_id INT)
RETURNS VOID AS $$
BEGIN
    UPDATE repair r
    SET total_cost =
          COALESCE((SELECT SUM(service_price)       FROM repair_service WHERE repair_id = p_repair_id), 0)
        + COALESCE((SELECT SUM(quantity * unit_price) FROM repair_part  WHERE repair_id = p_repair_id), 0)
    WHERE r.repair_id = p_repair_id;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION trg_recalc_repair_total()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        PERFORM fn_recalc_repair_total(OLD.repair_id);
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        PERFORM fn_recalc_repair_total(NEW.repair_id);
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_repair_service_total
AFTER INSERT OR UPDATE OR DELETE ON repair_service
FOR EACH ROW EXECUTE FUNCTION trg_recalc_repair_total();

CREATE TRIGGER trg_repair_part_total
AFTER INSERT OR UPDATE OR DELETE ON repair_part
FOR EACH ROW EXECUTE FUNCTION trg_recalc_repair_total();

-- ---------------------------------------------------------------------
-- TRIGGER 2: Fiyat verilmezse güncel katalog fiyatı kopyalanır
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_default_service_price()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.service_price IS NULL THEN
        SELECT service_cost INTO NEW.service_price FROM service WHERE service_id = NEW.service_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_repair_service_price
BEFORE INSERT ON repair_service
FOR EACH ROW EXECUTE FUNCTION trg_default_service_price();

CREATE OR REPLACE FUNCTION trg_default_part_price()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.unit_price IS NULL THEN
        SELECT unit_price INTO NEW.unit_price FROM spare_part WHERE part_id = NEW.part_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_repair_part_price
BEFORE INSERT ON repair_part
FOR EACH ROW EXECUTE FUNCTION trg_default_part_price();

-- ---------------------------------------------------------------------
-- TRIGGER 3: Parça kullanılınca stoktan düşülür (stok yetersizse hata)
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_update_stock()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        UPDATE spare_part SET stock_quantity = stock_quantity + OLD.quantity
        WHERE part_id = OLD.part_id;
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        UPDATE spare_part SET stock_quantity = stock_quantity - NEW.quantity
        WHERE part_id = NEW.part_id;
        -- stock_quantity >= 0 CHECK kısıtı yetersiz stokta hata fırlatır
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_repair_part_stock
AFTER INSERT OR UPDATE OR DELETE ON repair_part
FOR EACH ROW EXECUTE FUNCTION trg_update_stock();

-- ---------------------------------------------------------------------
-- VIEW: Tamir özeti (ödenen / kalan tutar)
-- ---------------------------------------------------------------------
CREATE VIEW v_repair_summary AS
SELECT r.repair_id,
       r.repair_date,
       r.status,
       c.name                           AS customer_name,
       v.plate_number,
       m.name                           AS mechanic_name,
       r.total_cost,
       COALESCE(SUM(p.amount), 0)              AS paid_amount,
       r.total_cost - COALESCE(SUM(p.amount), 0) AS remaining_amount
FROM repair r
JOIN vehicle  v ON v.vehicle_id  = r.vehicle_id
JOIN customer c ON c.customer_id = v.customer_id
LEFT JOIN mechanic m ON m.mechanic_id = r.mechanic_id
LEFT JOIN payment  p ON p.repair_id   = r.repair_id
GROUP BY r.repair_id, c.name, v.plate_number, m.name;

-- ---------------------------------------------------------------------
-- APP_USER: web uygulaması kullanıcıları (ER diyagramı dışında, auth için)
-- Şifreler pgcrypto ile bcrypt hash olarak saklanır.
-- ---------------------------------------------------------------------
CREATE TABLE app_user (
    user_id        SERIAL       PRIMARY KEY,
    username       VARCHAR(50)  NOT NULL UNIQUE,
    password_hash  TEXT         NOT NULL,
    role           VARCHAR(20)  NOT NULL CHECK (role IN ('admin', 'staff')),
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
);
