import json
from pathlib import Path

FRUITS = json.loads(Path(__file__).with_name('fruits.json').read_text(encoding='utf-8'))
BY_CLASS = {fruit['class_name']: fruit for fruit in FRUITS}
NUTRIENTS = tuple(FRUITS[0]['per100'])


def nutrients_for(grams):
    return {
        nutrient: round(sum(mass * BY_CLASS[name]['per100'][nutrient] / 100
                            for name, mass in grams.items()), 6)
        for nutrient in NUTRIENTS
    }
