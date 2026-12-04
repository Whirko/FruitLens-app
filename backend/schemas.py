from datetime import date as Date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

FruitName = Literal['apple', 'banana', 'pear', 'orange']
PositiveMass = Annotated[float, Field(ge=0, le=1_000_000, allow_inf_nan=False)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class SaveScene(InputModel):
    scan_id: str
    date: Date | None = None


class Portion(InputModel):
    date: Date
    grams: dict[FruitName, PositiveMass]

    @model_validator(mode='after')
    def require_mass(self):
        if not any(self.grams.values()):
            raise ValueError('Укажите массу хотя бы одного фрукта.')
        return self


class Meal(Portion):
    scene_id: str | None = None
    save_scene: SaveScene | None = None

    @model_validator(mode='after')
    def require_single_scene(self):
        if self.scene_id is not None and self.save_scene is not None:
            raise ValueError('Укажите одну исходную сцену.')
        return self


class Goals(InputModel):
    kcal: PositiveMass = 0
    protein: PositiveMass = 0
    fat: PositiveMass = 0
    carbs: PositiveMass = 0
