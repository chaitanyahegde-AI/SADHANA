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
    flavour_color  VARCHAR(7) NULL,                  -- liquid colour in the 3D view, e.g. #7A3E0A
    flavour_notes  VARCHAR(255) NULL,                -- e.g. "Smoky · Rich · Forest flowers"
    label_image    VARCHAR(255) NULL,                -- flat label artwork wrapped on the 3D bottle
    cutout_image   VARCHAR(255) NULL,                -- bottle photo on a transparent background (PNG)
    bottle_shape   VARCHAR(20) NOT NULL DEFAULT 'bottle',  -- bottle | jar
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
    wa_opt_in      TINYINT(1) NOT NULL DEFAULT 0,
    wa_opt_in_at   DATETIME NULL,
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
    provider_session_id  VARCHAR(255),               -- Stripe Checkout Session / PayPal order id
    delivery_option   VARCHAR(20) NOT NULL DEFAULT 'standard',   -- standard | express
    wa_consent        TINYINT(1) NOT NULL DEFAULT 0,
    preferred_lang    VARCHAR(10) NOT NULL DEFAULT 'en',
    courier           VARCHAR(100),
    tracking_url      VARCHAR(500),
    created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    paid_at           DATETIME NULL,
    shipped_at        DATETIME NULL,
    delivered_at      DATETIME NULL,
    INDEX idx_orders_status (order_status),
    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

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
    review_date  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Every WhatsApp message we try to send, with its delivery status from the webhook.
CREATE TABLE IF NOT EXISTS whatsapp_messages (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    order_id    INT NULL,
    to_number   VARCHAR(20) NOT NULL,
    template    VARCHAR(100) NOT NULL,
    lang        VARCHAR(10),
    wamid       VARCHAR(128) UNIQUE,                 -- Meta's message id
    status      VARCHAR(20) NOT NULL,                -- accepted|sent|delivered|read|failed|error|dry_run
    error       TEXT,
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_wa_order (order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Proof of WhatsApp opt-in / opt-out (Meta policy + GDPR/DPDP records). Append-only.
CREATE TABLE IF NOT EXISTS whatsapp_consents (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    customer_id   INT NULL,
    phone_e164    VARCHAR(20) NOT NULL,
    consent       TINYINT(1) NOT NULL,               -- 1 = opted in, 0 = opted out
    source        VARCHAR(30) NOT NULL,              -- checkout | whatsapp_stop | admin
    consent_text  VARCHAR(500),
    ip            VARCHAR(45),
    user_agent    VARCHAR(255),
    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_consent_phone (phone_e164)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Phase 3: 1 INR = rate_per_inr units of currency. Refresh with `python update_rates.py`.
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
