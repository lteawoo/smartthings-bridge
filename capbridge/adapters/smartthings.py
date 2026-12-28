"""SmartThings wire names for protocol-independent traits."""

from dataclasses import asdict, dataclass

from ..model import TRAITS as MODEL
from ..model import Trait


@dataclass(frozen=True, kw_only=True)
class WireTrait(Trait):
    capability: str
    attribute: str


BINDINGS = {
    "switch": ("switch", "switch"),
    "power": ("powerMeter", "power"),
    "energy": ("energyMeter", "energy"),
    "temperature": ("temperatureMeasurement", "temperature"),
    "humidity": ("relativeHumidityMeasurement", "humidity"),
    "battery": ("battery", "battery"),
    "level": ("switchLevel", "level"),
    "kelvin": ("colorTemperature", "colorTemperature"),
    "hue": ("colorControl", "hue"),
    "saturation": ("colorControl", "saturation"),
    "shade": ("windowShade", "windowShade"),
    "position": ("windowShadeLevel", "shadeLevel"),
    "button": ("button", "button"),
    "contact": ("contactSensor", "contact"),
    "motion": ("motionSensor", "motion"),
}
TRAITS = {
    key: WireTrait(**asdict(MODEL[key]), capability=cap, attribute=attr)
    for key, (cap, attr) in BINDINGS.items()
}
