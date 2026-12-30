"""Small labels keep the dot of the i. Below 17px Anek Latin at weight 600 closes it up on a plain screen."""

import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"


def pixels(size: str) -> float:
    number = float(re.match(r"[\d.]+", size).group())
    return number * 16 if size.endswith("rem") else number


class SmallLabels(unittest.TestCase):
    def test_no_rule_sets_a_small_size_and_a_bold_weight(self):
        seen = 0
        for sheet in sorted(WEB.glob("*.css")):
            text = re.sub(r"/\*.*?\*/", "", sheet.read_text(), flags=re.S)
            for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
                size = re.search(r"font-size:\s*([\d.]+(?:px|rem))", body)
                weight = re.search(r"font-weight:\s*(\d+)", body)
                if not size or not weight or pixels(size.group(1)) >= 17:
                    continue
                seen += 1
                narrow = re.search(r"font-stretch:\s*(\d+)%", body)
                most = 500 if narrow and int(narrow.group(1)) < 100 else 550
                self.assertLessEqual(int(weight.group(1)), most, f"{sheet.name}: {selector.strip()}")
        self.assertGreater(seen, 0)

    def test_the_label_weight_is_light_enough(self):
        self.assertRegex((WEB / "base.css").read_text(), r"--label: 550;")


if __name__ == "__main__":
    unittest.main()
