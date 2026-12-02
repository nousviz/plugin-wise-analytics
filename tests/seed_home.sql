-- tests/seed_home.sql — fixture rows for test_home_sql.py (v0.3.0).
--
-- Invented names and amounts. Dates are relative to now() so "the last 30
-- days" means the same thing whenever the test runs. Loaded on top of
-- seed.sql; its ids start at 1000 and its balances at 300001 to stay clear.
--
-- Covers what Wise sends with statement_type FLAT:
--   a payment with its own fee line, a file and a wise.com link   (TRANSFER-501)
--   a payment with a note holding literal % and _                 (TRANSFER-502)
--   a deposit with its fee line                                    (TRANSFER-503)
--   a conversion: debit, fee line, credit on the other balance     (BALANCE-601)
--   a payment with no fee line, as COMPACT statements send it      (TRANSFER-504)
--   an attachment link that is not a wise.com address              (TRANSFER-506)
--   a payment older than 12 months                                 (TRANSFER-507)

INSERT INTO wise_balances (balance_id, profile_id, currency, type, amount_value, visible) VALUES
  (300001, 7, 'EUR', 'STANDARD', 1000.00, true),
  (300002, 7, 'USD', 'STANDARD', 5000.00, true),
  (300003, 7, 'CAD', 'STANDARD', 2000.00, true),   -- no statement line: has not moved
  (300004, 7, 'GBP', 'STANDARD',   50.00, true);   -- no rate synced: cannot be converted

INSERT INTO wise_rates (source_currency, target_currency, rate_date, rate) VALUES
  ('EUR', 'USD', current_date - 3, 1.0500000000),  -- an older rate, must lose to the latest
  ('EUR', 'USD', current_date,     1.1000000000),
  ('CAD', 'USD', current_date,     0.7000000000);

INSERT INTO wise_statement_lines
  (id, reference_number, balance_id, profile_id, currency, line_type, line_date,
   amount_value, fee_value, running_balance_value, exchange_rate, detail_type,
   description, payment_reference, raw_data, search_text)
VALUES
  (1001, 'TRANSFER-501', 300001, 7, 'EUR', 'DEBIT', now() - interval '2 days',
   -640.00, 8.20, 1000.00, 1.1016, 'TRANSFER', 'Sent money to Northlight Studio OÜ', 'INV-4417',
   '{"details":{"type":"TRANSFER","recipient":{"name":"Northlight Studio OÜ"}},
     "exchangeDetails":{"toAmount":{"value":705.00,"currency":"USD"},"rate":1.1016},
     "attachment":{"note":null,"items":[{"id":"f-1","type":"REPORTING_FILE_RECEIPT"}],
                   "downloadLink":"https://wise.com/user/account/activities/by-resource/TRANSFER/501"}}',
   'Sent money to Northlight Studio OÜ INV-4417 TRANSFER-501 DEBIT EUR -640.00'),
  (1002, 'FEE-TRANSFER-501', 300001, 7, 'EUR', 'DEBIT', now() - interval '2 days',
   -8.20, 0, 1640.00, NULL, 'TRANSFER', 'Wise charges for: TRANSFER-501', 'INV-4417',
   '{"details":{"type":"TRANSFER","recipient":{"name":"Wise"}},"attachment":null}',
   'Wise charges for: TRANSFER-501'),

  (1003, 'TRANSFER-502', 300001, 7, 'EUR', 'DEBIT', now() - interval '10 days',
   -200.00, 2.00, 1836.40, NULL, 'TRANSFER', 'Sent money to Kestrel Media Ltd', 'KM-1142',
   '{"details":{"type":"TRANSFER","recipient":{"name":"Kestrel Media Ltd"}},
     "attachment":{"note":"Q4 sponsorship 50%_off","items":[]}}',
   'Sent money to Kestrel Media Ltd KM-1142 TRANSFER-502 DEBIT EUR -200.00'),
  (1004, 'FEE-TRANSFER-502', 300001, 7, 'EUR', 'DEBIT', now() - interval '10 days',
   -2.00, 0, 2036.40, NULL, 'TRANSFER', 'Wise charges for: TRANSFER-502', 'KM-1142', '{}',
   'Wise charges for: TRANSFER-502'),

  (1005, 'TRANSFER-503', 300001, 7, 'EUR', 'CREDIT', now() - interval '12 days',
   700.00, 0.64, 2038.40, NULL, 'DEPOSIT', 'Received money from Juniper Analytics Inc', 'Payout November',
   '{"details":{"type":"DEPOSIT","senderName":"Juniper Analytics Inc"},"attachment":null}',
   'Received money from Juniper Analytics Inc Payout November TRANSFER-503 CREDIT EUR 700.00'),
  (1006, 'FEE-TRANSFER-503', 300001, 7, 'EUR', 'DEBIT', now() - interval '12 days',
   -0.64, 0, 1338.40, NULL, 'DEPOSIT', 'Wise charges for: TRANSFER-503', 'Payout November', '{}',
   'Wise charges for: TRANSFER-503'),

  (1007, 'BALANCE-601', 300001, 7, 'EUR', 'DEBIT', now() - interval '20 days',
   -500.00, 2.50, 1339.04, 1.09, 'CONVERSION', 'Converted 500.00 EUR to 545.00 USD', NULL,
   '{"details":{"type":"CONVERSION","sourceAmount":{"value":500.00,"currency":"EUR"},
                "targetAmount":{"value":545.00,"currency":"USD"}},
     "exchangeDetails":{"fromAmount":{"value":500.00,"currency":"EUR"},
                        "toAmount":{"value":545.00,"currency":"USD"},"rate":1.09}}',
   'Converted 500.00 EUR to 545.00 USD BALANCE-601'),
  (1008, 'FEE-BALANCE-601', 300001, 7, 'EUR', 'DEBIT', now() - interval '20 days',
   -2.50, 0, 1839.04, NULL, 'CONVERSION', 'Wise charges for: BALANCE-601', NULL, '{}',
   'Wise charges for: BALANCE-601'),
  (1009, 'BALANCE-601', 300002, 7, 'USD', 'CREDIT', now() - interval '20 days',
   545.00, 0, 5300.00, 1.09, 'CONVERSION', 'Converted 500.00 EUR to 545.00 USD', NULL,
   '{"details":{"type":"CONVERSION"},
     "exchangeDetails":{"toAmount":{"value":545.00,"currency":"USD"}}}',
   'Converted 500.00 EUR to 545.00 USD BALANCE-601'),

  (1010, 'TRANSFER-504', 300002, 7, 'USD', 'DEBIT', now() - interval '40 days',
   -300.00, 0, 4755.00, NULL, 'TRANSFER', 'Sent money to Marlowe Hosting', 'HOST-1',
   '{"details":{"type":"TRANSFER","recipient":{"name":"Marlowe Hosting"}}}',
   'Sent money to Marlowe Hosting HOST-1 TRANSFER-504 DEBIT USD -300.00'),

  (1011, 'TRANSFER-505', 300002, 7, 'USD', 'CREDIT', now() - interval '200 days',
   1000.00, 0, 5055.00, NULL, 'DEPOSIT', 'Received money from Juniper Analytics Inc', 'Payout May',
   '{"details":{"type":"DEPOSIT","senderName":"Juniper Analytics Inc"}}',
   'Received money from Juniper Analytics Inc Payout May TRANSFER-505 CREDIT USD 1000.00'),

  (1012, 'TRANSFER-506', 300001, 7, 'EUR', 'DEBIT', now() - interval '5 days',
   -50.00, 0, 1836.40, NULL, 'TRANSFER', 'Sent money to Tala Reyes', 'Contract',
   '{"details":{"type":"TRANSFER","recipient":{"name":"Tala Reyes"}},
     "attachment":{"note":"  ","items":[],"downloadLink":"javascript:alert(1)"}}',
   'Sent money to Tala Reyes Contract TRANSFER-506 DEBIT EUR -50.00'),

  (1013, 'TRANSFER-507', 300001, 7, 'EUR', 'DEBIT', now() - interval '400 days',
   -100.00, 0, 1339.04, NULL, 'TRANSFER', 'Sent money to Halden Translations', 'HT-0001',
   '{"details":{"type":"TRANSFER","recipient":{"name":"Halden Translations"}}}',
   'Sent money to Halden Translations HT-0001 TRANSFER-507 DEBIT EUR -100.00');
