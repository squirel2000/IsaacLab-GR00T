from .model import StageDef

SHORT = ["Intake", "Preflight", "Ground", "Compose", "CPU check", "Rehearse", "Diagnose", "Admit", "Register"]
GROUPS = ["A Define"] * 2 + ["B Build"] * 3 + ["C Verify"] * 3 + ["D Distill"]
SKILL_STAGES = [StageDef(f"S{i}", title, gate, artifact, SHORT[i], GROUPS[i]) for i, (title, gate, artifact) in enumerate([
    ("Intake", "Zero errors and human answers", "Task Card and Sensor Manifest"),
    ("Preflight: prove the signals are alive (not that the skill works)", "All preflight checks pass", "s1_preflight/report.md"),
    ("Ground: base library by measurement", "Measurements within phase budget", "Measurement ids in Task Card"),
    ("Compose", "Graph and verifiers pass static checks", "Behaviour graph"),
    ("Offline CPU check", "Reproduce failure and clear new design", "failure_analysis check"),
    ("Rehearse", "Paired full-graph run passes", "Episode manifest and draft card"),
    ("Diagnose", "Stop after three rounds without improvement", "Round report"),
    ("Admit", "Fresh seeds, DR, Wilson bound and paired regression", "Admission evidence"),
    ("Register and distill", "Skill lint and coupled partner checks pass", "Registry and reproduction record"),
])]
