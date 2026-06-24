-- Migration 044: raise paper_capital back to ₹5,00,000.
--
-- Analysis of 1,685 closed trades showed the system is only profitable
-- after broker costs when invested ≥₹30,000 per trade. At ₹1L capital,
-- risk-based sizing produces ₹3K–₹15K positions — too small to cover the
-- ₹54 round-trip cost. At ₹5L, typical positions hit ₹30K–₹1.5L.
UPDATE system_config
SET parameter_value = '500000', default_value = '500000'
WHERE parameter_name = 'paper_capital';
