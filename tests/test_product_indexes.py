"""Every table that points at a product (FOREIGN KEY (store_id, product_id)) has a primary
key or an index starting with (store_id, product_id). Without one, deleting a product for good
(its rows go too: ON DELETE CASCADE) makes Postgres read the whole table."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ProductIndexTests(unittest.TestCase):
    def test_tables_pointing_at_a_product_have_an_index(self):
        text = "\n".join(
            path.read_text(encoding="utf-8")
            for path in sorted((ROOT / "migration" / "versions").glob("0*.py"))
        )
        missing = []
        for match in re.finditer(r"CREATE TABLE (\w+)\s*\((.*?)\n\s*\)", text, re.S):
            table, body = match.groups()
            if "FOREIGN KEY (store_id, product_id)" not in body:
                continue
            keys = re.findall(r"PRIMARY KEY \(([^)]*)\)", body)
            keys += re.findall(
                rf"CREATE (?:UNIQUE )?INDEX (?:IF NOT EXISTS )?\w+\s+ON {table} \(([^)]*)\)", text
            )
            if not any(key.replace(" ", "").startswith("store_id,product_id") for key in keys):
                missing.append(table)
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
