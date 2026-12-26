-- Sadhana: full schema for a FRESH database.
-- For your existing honey_business DB, run `python migrate.py` instead:
-- it runs this file (CREATE TABLE IF NOT EXISTS is a no-op for tables you
-- already have) and then adds any missing columns to them.
--
-- Money: products.price is in INR. Every order stores its own currency, and
-- order amounts / order_items.price_per_unit are in that order's currency.

CREATE TABLE IF NOT EXISTS categories (
    category_id    INT AUTO_INCREMENT PRIMARY KEY,
    name           VARCHAR(100) NOT NULL,
    slug           VARCHAR(120) NOT NULL UNIQUE,
    description    VARCHAR(255),
    image          VARCHAR(255),                     -- e.g. /static/images/category-wild-honey.jpg
    sort_order     INT NOT NULL DEFAULT 0
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS products (
    product_id     INT AUTO_INCREMENT PRIMARY KEY,
    product_name   VARCHAR(255) NOT NULL,
    slug           VARCHAR(255) UNIQUE,
    category_id    INT NULL,
    short_desc     VARCHAR(255),                     -- one line on product cards
    description    TEXT,
    details        TEXT,                             -- "Key: Value" per line, shown in the Details tab
    price          DECIMAL(10,2) NOT NULL,           -- INR, selling price
    mrp            DECIMAL(10,2) NULL,               -- INR, struck-through old price (optional)
    badge          VARCHAR(30) NULL,                 -- New | Bestseller | Best value ...
    stock          INT NOT NULL DEFAULT 100,
    is_active      TINYINT(1) NOT NULL DEFAULT 1,
    image          VARCHAR(255),
    weight_grams   INT NOT NULL DEFAULT 500,         -- for international shipping rates
    flavour_color  VARCHAR(7) NULL,                  -- page colour in the product book, e.g. #7A3E0A
    flavour_notes  VARCHAR(255) NULL,                -- e.g. "Smoky · Rich · Forest flowers"
    created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_products_category (category_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS product_images (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    product_id  INT NOT NULL,
    image       VARCHAR(255) NOT NULL,
    sort_order  INT NOT NULL DEFAULT 0,
    INDEX idx_pimg_product (product_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS customers (
    customer_id    INT AUTO_INCREMENT PRIMARY KEY,
    name           VARCHAR(255),
    email          VARCHAR(255) UNIQUE,
    username       VARCHAR(100) UNIQUE,
    password       VARCHAR(255),
    phone          VARCHAR(20),                      -- legacy: digits only
    phone_e164     VARCHAR(20),                      -- +919876543210
    address        TEXT,
    country        CHAR(2),
    preferred_lang VARCHAR(10) NOT NULL DEFAULT 'en',
    email_verified TINYINT(1) NOT NULL DEFAULT 0,    -- 1 = Google confirmed that this email is theirs
    created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_customers_phone_e164 (phone_e164)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS orders (
    order_id          INT AUTO_INCREMENT PRIMARY KEY,
    order_code        VARCHAR(20) UNIQUE,            -- SAD1042 (what humans see)
    pay_token         VARCHAR(64) UNIQUE,            -- unguessable, used in /pay/<token> links
    customer_id       INT,
    order_status      VARCHAR(30) NOT NULL DEFAULT 'pending_payment',
                      -- pending_payment | paid | shipped | delivered | cancelled
    customer_name     VARCHAR(255),
    phone_e164        VARCHAR(20),
    contact_email     VARCHAR(255),                  -- where updates about this order go
    shipping_address  TEXT,
    country           CHAR(2) NOT NULL DEFAULT 'IN',
    currency          CHAR(3) NOT NULL DEFAULT 'INR',
    fx_rate           DECIMAL(18,8) NOT NULL DEFAULT 1,   -- 1 INR = fx_rate <currency>
    subtotal          DECIMAL(12,2) NOT NULL DEFAULT 0,
    shipping_fee      DECIMAL(12,2) NOT NULL DEFAULT 0,
    tax               DECIMAL(12,2) NOT NULL DEFAULT 0,
    total             DECIMAL(12,2) NOT NULL DEFAULT 0,
    payment_method    VARCHAR(20),                   -- upi | stripe | paypal | cash | bank
    payment_ref       VARCHAR(255),                  -- UTR / Stripe PaymentIntent / PayPal capture id
    customer_payment_ref VARCHAR(100),               -- UTR typed by the customer on the pay page
    customer_upi_id   VARCHAR(100),                  -- UPI ID the customer says they paid from
    reminded_at       DATETIME NULL,                 -- last payment reminder
    provider_session_id  VARCHAR(255),               -- Stripe Checkout Session / PayPal order id
    delivery_option   VARCHAR(20) NOT NULL DEFAULT 'standard',   -- standard | express
    preferred_lang    VARCHAR(10) NOT NULL DEFAULT 'en',
    courier           VARCHAR(100),
    tracking_url      VARCHAR(500),
    created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    paid_at           DATETIME NULL,
    shipped_at        DATETIME NULL,
    delivered_at      DATETIME NULL,
    INDEX idx_orders_status (order_status),
    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 /*T![auto_id_cache] AUTO_ID_CACHE=1 */;

CREATE TABLE IF NOT EXISTS order_items (
    order_item_id   INT AUTO_INCREMENT PRIMARY KEY,
    order_id        INT NOT NULL,
    product_id      INT,
    product_name    VARCHAR(255),                    -- snapshot at time of order
    quantity        INT NOT NULL,
    price_per_unit  DECIMAL(12,2) NOT NULL,          -- in orders.currency
    CONSTRAINT fk_items_order FOREIGN KEY (order_id) REFERENCES orders(order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS payments (
    payment_id      INT AUTO_INCREMENT PRIMARY KEY,
    order_id        INT NOT NULL,
    payment_method  VARCHAR(20),
    payment_status  VARCHAR(20),
    amount          DECIMAL(12,2),
    currency        CHAR(3) NOT NULL DEFAULT 'INR',
    provider_ref    VARCHAR(255),
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_payments_order FOREIGN KEY (order_id) REFERENCES orders(order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS reviews (
    review_id    INT AUTO_INCREMENT PRIMARY KEY,
    customer_id  INT NOT NULL,
    product_id   INT NOT NULL,
    rating       INT NOT NULL,
    comment      TEXT,
    order_id     INT NULL,                           -- set when written from the order page (verified buyer)
    is_hidden    TINYINT(1) NOT NULL DEFAULT 0,      -- hidden by admin
    review_date  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Messages between the shop and a customer, one thread per order (shown on the order page and in admin).
CREATE TABLE IF NOT EXISTS messages (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    order_id          INT NOT NULL,
    sender            VARCHAR(10) NOT NULL,          -- store | customer
    body              TEXT NOT NULL,
    is_auto           TINYINT(1) NOT NULL DEFAULT 0, -- automatic update (order placed, paid, shipped...)
    read_by_store     TINYINT(1) NOT NULL DEFAULT 0,
    read_by_customer  TINYINT(1) NOT NULL DEFAULT 0,
    created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_messages_order (order_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Browsers/phones that asked to be notified about an order's updates (Web Push).
CREATE TABLE IF NOT EXISTS push_subscriptions (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    order_id    INT NOT NULL,
    endpoint    VARCHAR(600) NOT NULL,
    p256dh      VARCHAR(200) NOT NULL,
    auth        VARCHAR(100) NOT NULL,
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_push_order (order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS exchange_rates (
    currency      CHAR(3) PRIMARY KEY,
    rate_per_inr  DECIMAL(18,8) NOT NULL,
    updated_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Phase 3: international shipping, priced in INR. country_code '*' = any other country.
CREATE TABLE IF NOT EXISTS shipping_rates (
    country_code   CHAR(2) PRIMARY KEY,
    zone_name      VARCHAR(50),
    base_fee_inr   DECIMAL(10,2) NOT NULL,           -- first 500 g
    per_500g_inr   DECIMAL(10,2) NOT NULL,           -- each additional 500 g
    eta_days       VARCHAR(20),
    enabled        TINYINT(1) NOT NULL DEFAULT 1
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Order tracking timeline (one row per status change).
CREATE TABLE IF NOT EXISTS order_events (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    order_id    INT NOT NULL,
    status      VARCHAR(30) NOT NULL,
    note        VARCHAR(255),
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_events_order (order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS wishlist (
    customer_id  INT NOT NULL,
    product_id   INT NOT NULL,
    created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (customer_id, product_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS addresses (
    address_id   INT AUTO_INCREMENT PRIMARY KEY,
    customer_id  INT NOT NULL,
    label        VARCHAR(30) NOT NULL DEFAULT 'Home',
    name         VARCHAR(100) NOT NULL,
    phone_e164   VARCHAR(20) NOT NULL,
    line1        VARCHAR(500) NOT NULL,
    city         VARCHAR(100) NOT NULL,
    state        VARCHAR(100),
    postal_code  VARCHAR(20) NOT NULL,
    country      CHAR(2) NOT NULL DEFAULT 'IN',
    is_default   TINYINT(1) NOT NULL DEFAULT 0,
    created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_addr_customer (customer_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS newsletter (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    email       VARCHAR(255) NOT NULL UNIQUE,
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
