import g
import random

spiel = g.Game(980, 600, bg_color=g.colors.CORNFLOWER_BLUE)


kreis = spiel.add_circle(100, 200, 50, g.colors.CORAL, collider=True)
spieler_motor = kreis.add_top_down_motor(
    speed=600,
    acceleration=2400,
    deceleration=3200,
)

MünzenCount = 5
leben = 100
GesammelteMünzen = 0

def on_kreis_overlap(other: g.GameObject):
    global GesammelteMünzen
    if other.name == "Münze":
        print("berührt münze")
        other.delete()
        GesammelteMünzen += 1
        if GesammelteMünzen >= MünzenCount:
            spiel.quit()


def on_kreis_collision(cc: g.CollisionContact):
    global leben
    if cc.other.name == "Gegner":
        leben -= 1
        text_leben.text = "Leben: " + str(leben)
        if(leben <= 0):
            spiel.quit()


kreis.on_overlap(on_kreis_overlap)
kreis.on_collision(on_kreis_collision)
"""
Verteile 5 Münzen and zufälligen Positionen


münzen = []

zufall_x = random.randint(0, spiel.width)
zufall_y = random.randint(0, spiel.height)

münzen.append(...)
"""

text_leben = spiel.add_text(100, spiel.height-20, "Leben: " + str(leben), font_size=30, screen_space=True).require_component(g.TextRenderer)

münzen = []
for i in range(MünzenCount):

    münze = spiel.add_circle(20, 200, 10, g.colors.GOLD, collider=True)
    münze.require_component(g.Collider).sensor = True

    zufall_x = random.randint(0, spiel.width)
    zufall_y = random.randint(0, spiel.height)
    münze.x = zufall_x
    münze.y = zufall_y
    münze.name = "Münze"
    münzen.append(münze)


GegnerCount = 5

Gegner: list[g.GameObject] = []
GegnerMotoren: list[g.TopDownMotor] = []
for i in range(GegnerCount):
    zufall_x = random.randint(0, spiel.width)
    zufall_y = random.randint(0, spiel.height)
    NeuerGegner = spiel.add_circle(
        zufall_x,
        zufall_y,
        30,
        g.colors.RED,
        collider=True,
    )
    NeuerGegner.name = "Gegner"
    Gegner.append(NeuerGegner)
    GegnerMotoren.append(
        NeuerGegner.add_top_down_motor(
            speed=200,
            acceleration=1000,
            deceleration=1400,
        )
    )


def update(delta_time):
    global leben, GesammelteMünzen
    del delta_time
    spiel.camera.position = kreis.position

    richtung_x = 0
    richtung_y = 0
    if spiel.input.pressed(g.Key.W):
        richtung_y += 1
    if spiel.input.pressed(g.Key.D):
        richtung_x += 1
    if spiel.input.pressed(g.Key.A):
        richtung_x -= 1
    if spiel.input.pressed(g.Key.S):
        richtung_y -= 1
    spieler_motor.move((richtung_x, richtung_y))
            
    for GegnerObjekt, GegnerMotor in zip(Gegner, GegnerMotoren):
        GegnerObjekt.rotate_towards(kreis.position, 10)
        GegnerMotor.move_towards(kreis)



spiel.run("Hugo's Spiel", update=update)