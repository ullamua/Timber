EQ_LABELS = ["62", "122", "225", "416", "770", "1.4k", "2.6k", "4.9k", "9k", "14k"]

DEFAULTS = {name: 0 for name in
            ["preamp", "bass", "clarity", "warmth", "dialogue", "dynamic", "boost", "width",
             "surround", "ambience", "karaoke", "spin", "filter", "bypass"]}
DEFAULTS.update(room=0.5, speed=0.5)
DEFAULTS.update({f"eq{i}": 0 for i in range(10)})


def preset(eq=None, **values):
    if eq:
        values.update({f"eq{i}": gain for i, gain in enumerate(eq)})
    return values


def fxsound(clarity, width, ambience, dynamic, bass, eq):
    """Factory values from FxSound's own preset files, which use 0 to 127."""
    return preset(eq, clarity=clarity / 127, width=width / 127, ambience=ambience / 127 * 0.6,
                  dynamic=dynamic / 127, bass=bass / 127)


FACTORY = {
    "Flat": preset(),
    "General": fxsound(50, 20, 0, 60, 60, [0, 0, 1, 2, 0, -1, 0, -1, -2, 0]),
    "Music": fxsound(50, 35, 35, 20, 60, [0, 2, 2, 1, 0, 0, 0, -1, 0, 2]),
    "Movies": preset([0, 0, 2, 0, 2, 2, 1, -1, 0, 2], clarity=0.45, surround=0.7, dialogue=0.35,
                     dynamic=0.55, bass=0.3, ambience=0.08),
    "Gaming": preset([0, 0, 1, 0, 0, 0, 2, 3, 2, 1], clarity=0.35, surround=0.8, width=0.25,
                     dynamic=0.5, bass=0.25),
    "Voice": fxsound(72, 0, 0, 95, 0, [0, -4, -2, 2, 4, 5, 3, 3, 5, -11]),
    "Streaming": fxsound(35, 35, 0, 54, 35, [0, 0, 0, 0, 1, 1, 1, -1, 0, 2]),
    "TV": fxsound(50, 50, 20, 60, 45, [0, 0, 1, 0, 1, 0, 1, -1, -1, 2]),
    "Bass Boost": fxsound(30, 35, 35, 20, 75, [0, 3, 3, 2, 1, -1, -1, -1, -1, 0]),
    "Volume Boost": fxsound(32, 20, 0, 103, 35, [0, 3, 2, 2, 0, 0, 1, 1, 2, 2]),
    "Laptop": preset([-6, 1, 3, 1, 0, 0, 1, 2, 1, 0], bass=0.75, clarity=0.4, dynamic=0.6,
                     boost=0.25, width=0.35),
    "3D Theatre": preset(surround=1.0, width=0.4, ambience=0.18, room=0.7, bass=0.4,
                         clarity=0.35, dynamic=0.25),
    "Concert": preset(ambience=0.5, room=0.9, width=0.5, bass=0.3, clarity=0.2),
    "8D": preset(spin=1.0, speed=0.45, ambience=0.22, room=0.65, bass=0.3, clarity=0.2),
    "Night": preset([-4, -3, -1, 0, 1, 1, 1, 0, -1, -2], dynamic=0.9, dialogue=0.4),
    "Lo-fi": preset(filter=4, warmth=0.6, ambience=0.08),
    "Next Room": preset(filter=2, room=0.6),
    "Underwater": preset(filter=1, ambience=0.2),
    "Karaoke": preset(karaoke=1.0, ambience=0.2, bass=0.2),
}
