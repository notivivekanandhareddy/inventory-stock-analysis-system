CREATE DATABASE IF NOT EXISTS inventory_stock_db
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE inventory_stock_db;

-- Users table is also created by app.py.
CREATE TABLE IF NOT EXISTS products (
  product_id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NULL,
  sku VARCHAR(40) NOT NULL,
  product_name VARCHAR(120) NOT NULL,
  category VARCHAR(80) NOT NULL,
  unit_price DECIMAL(12,2) NOT NULL CHECK (unit_price >= 0),
  purchase_price DECIMAL(12,2) NOT NULL DEFAULT 0 CHECK (purchase_price >= 0),
  quantity INT NOT NULL DEFAULT 0 CHECK (quantity >= 0),
  reorder_level INT NOT NULL DEFAULT 5 CHECK (reorder_level >= 0),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_user_sku (user_id, sku)
);

CREATE TABLE IF NOT EXISTS stock_movements (
  movement_id INT AUTO_INCREMENT PRIMARY KEY,
  product_id INT NOT NULL,
  movement_type ENUM('IN','OUT') NOT NULL,
  quantity INT NOT NULL CHECK (quantity > 0),
  note VARCHAR(255),
  movement_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  profit_per_unit DECIMAL(12,2) NOT NULL DEFAULT 0,
  profit_total DECIMAL(14,2) NOT NULL DEFAULT 0,
  FOREIGN KEY (product_id) REFERENCES products(product_id)
);
