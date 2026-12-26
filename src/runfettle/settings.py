from dataclasses import dataclass
from pathlib import Path

from .contracts import Invalid, fields, read_json
from .db import Database
from .inference import LocalModel


@dataclass(frozen=True)
class Settings:
    root: Path

    @property
    def control(self):
        return Database(self.root / "control.sqlite")

    @property
    def connector(self):
        return Database(self.root / "connector.sqlite")

    def model(self):
        with (self.root / "model.json").open("rb") as stream:
            data = read_json(stream.read(8193))
        fields(data, "endpoint", "alias", "weights", "runtime")
        if not all(isinstance(x, str) for x in data.values()):
            raise Invalid("model configuration requires text values")
        return LocalModel(**data)
