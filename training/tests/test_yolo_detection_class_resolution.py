"""Sikkerhetsnett for modell-til-app-mappingen i server/main.py."""
from pathlib import Path
import ast


SERVER = Path(__file__).resolve().parents[2] / "server" / "main.py"


def load_resolution_function():
    """Last bare mapping-konstanter/-funksjon uten å starte FastAPI eller YOLO."""
    tree = ast.parse(SERVER.read_text(encoding="utf-8"))
    wanted = {"CLASS_MAP", "GENERIC_OBSERVATION_CLASS", "GENERIC_OBSERVATION", "resolve_detection_class"}
    nodes = [node for node in tree.body if getattr(node, "name", None) in wanted or any(
        getattr(target, "id", None) in wanted for target in getattr(node, "targets", [])
    )]
    namespace = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SERVER), "exec"), namespace)
    return namespace["resolve_detection_class"]


def main():
    resolve = load_resolution_function()
    assert resolve("observasjon") == ("OBS", "Uavklart observasjon — velg type ved gjennomgang")
    assert resolve("skjot_forsk")[0] == "DJO"
    assert resolve("person") is None
    print("yolo_detection_class_resolution_ok")


if __name__ == "__main__":
    main()
