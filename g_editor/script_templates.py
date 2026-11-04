from __future__ import annotations


SCRIPT_TEMPLATES = (
    "Empty Script",
    "Empty UI Script",
    "Platformer Player",
    "Top-Down Player",
    "Empty UI Element Script",
)


def script_source(class_name: str, component_type: str, template: str) -> str:
    if template not in SCRIPT_TEMPLATES:
        raise ValueError(f"unknown script template: {template!r}")
    if template == "Empty UI Element Script":
        imports = (
            "from g import UIDraw, UIElementScript, "
            "scene_ui_element_script"
        )
        requirement = ""
        body = (
            "    def on_load(self) -> None:\n"
            "        pass\n\n"
            "    def update(self, delta_time: float) -> None:\n"
            "        pass\n\n"
            "    def draw(self, canvas: UIDraw) -> None:\n"
            "        pass\n"
        )
        decorator = "scene_ui_element_script"
        base = "UIElementScript"
        description = "Project-owned behavior attached to a GUI element."
    elif template == "Empty UI Script":
        imports = "from g import UIScript, scene_ui_script"
        requirement = ""
        body = (
            "    def on_load(self) -> None:\n"
            "        pass\n\n"
            "    def update(self, delta_time: float) -> None:\n"
            "        pass\n"
        )
        decorator = "scene_ui_script"
        base = "UIScript"
        description = "Project-owned behavior attached to a UI view."
    elif template == "Empty Script":
        imports = (
            "import g\n\n"
            "from g import fields"
        )
        requirement = ""
        body = (
            "    def on_ready(self) -> None:\n"
            "        pass\n\n"
            "    def update(self, delta_time: float) -> None:\n"
            "        pass\n"
        )
        decorator = "g.scene_component"
        base = "g.Script"
        description = "Project-owned behavior attached to a game object."
    else:
        platformer = template == "Platformer Player"
        motor = "PlatformerMotor" if platformer else "TopDownMotor"
        imports = f"from g import Script, scene_component, requires_components, {motor}"
        if platformer:
            imports += ", Key"
        requirement = f"@requires_components({motor}, auto_add=True)\n"
        decorator = "scene_component"
        base = "Script"
        description = "Project-owned behavior attached to a game object."
        body = (
            "    def on_ready(self) -> None:\n"
            f"        self.motor = self.game_object.require_component({motor})\n\n"
            "    def update(self, delta_time: float) -> None:\n"
        )
        if platformer:
            body += (
                '        self.motor.move(self.input.get_axis("x"))\n'
                "        if any(self.input.just_pressed(key) for key in (Key.W, Key.SPACE)):\n"
                "            self.motor.jump()\n"
            )
        else:
            body += (
                '        self.motor.move((self.input.get_axis("x"), self.input.get_axis("y")))\n'
            )
    return (
        f'"""{class_name} game behavior."""\n\n'
        f"{imports}\n\n\n"
        f"{requirement}"
        f'@{decorator}("{component_type}")\n'
        f"class {class_name}({base}):\n"
        f'    """{description}"""\n\n'
        f"{body}"
    )
