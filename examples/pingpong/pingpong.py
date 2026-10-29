from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import g

EXAMPLE_DIR = Path(__file__).resolve().parent

spiel = g.Game(1960, 1080)
spiel.resources.asset_root = EXAMPLE_DIR
sound_beep = spiel.resources.load_sound("beep.wav")
sound_fail = spiel.resources.load_sound("fail.wav")
sound_glitch = spiel.resources.load_sound("glitch.wav")

font = spiel.resources.load_font("retro_pong.ttf")

spiel.add_line((spiel.width/2, 0), (spiel.width/2, spiel.height), (150, 150, 150), 10)
# x, y, width, height, color
paddle1 = spiel.add_rect(40, spiel.height/2, 25, 200, g.colors.WHITE, collider=True)
# paddle 2
paddle2 = spiel.add_rect(spiel.width-40, spiel.height /2, 25, 200, g.colors.WHITE, collider=True)
ball = spiel.add_circle(spiel.width/2, spiel.height/2, 15, g.colors.WHITE, collider=True)

punkte1 = spiel.add_text(spiel.width/2 - 100, spiel.height-30, "0", font=font, font_size=60, color=(150,150,150))
punkte2 = spiel.add_text(spiel.width/2 + 100, spiel.height-30, "0", font=font, font_size=60, color=(150,150,150))
win_text = spiel.add_text(spiel.width/2 , spiel.height/2, "P1 wins!", font=font, font_size=120, color=(150, 150, 150))
win_text = win_text.require_component(g.TextRenderer)
win_text.opacity = 0

end_text = spiel.add_text(spiel.width/2, 200, "Druecke Enter um neu zu starten", font=font, font_size=30, color=(150,150,150))
end_text = end_text.require_component(g.TextRenderer)
end_text.opacity = 0

punkte1 = punkte1.require_component(g.TextRenderer)
punkte2 = punkte2.require_component(g.TextRenderer)


spiel.input.bind_axis("p1", g.Key.S, g.Key.W)
spiel.input.bind_axis("p2", g.Key.DOWN, g.Key.UP)

ball_is_moving = False
winner = None
speed = 500


def reset_game():
    global ball_is_moving, winner, speed
    ball_is_moving = False
    winner = None
    speed = 500
    ball.position = (spiel.width/2, spiel.height/2)
    paddle1.position = (40, spiel.height/2)
    paddle2.position = (spiel.width-40, spiel.height/2)
    punkte1.text = "0"
    punkte2.text = "0"
    win_text.opacity = 0
    end_text.opacity = 0

def start_game():
    reset_game()
    spiel.gui.close_menu()

def continue_game():
    spiel.gui.close_menu()

def show_main_menu():
    reset_game()
    spiel.gui.close_menu()
    spiel.gui.open_menu("Main Menu")

main_menu = g.VBox(
    g.Label("Pong", font=font, font_size=100),
    g.Button(
        "Spielen",
        on_click=start_game,
        font=font,
        font_size=60,
        width=400,
        height=120,
    ),
    g.HBox(
        g.Label("Spieler 1: W  (oben) S (unten)", font=font, font_size=30),
        g.Label("Spieler 2: ⬆️ (oben) ⬇️ (unten)", font=font, font_size=30),
        spacing = 200
    ),
    width=spiel.width,
    height=spiel.height,
    spacing=250
)

pause_menu = g.VBox(
    g.Label("Pause", font=font, font_size=100),
    g.Button(
        "Weiterspielen",
        on_click=continue_game,
        font=font,
        font_size=50,
        width=500,
        height=100,
    ),
    g.Button(
        "Zurück zum Hauptmenü",
        on_click=show_main_menu,
        font=font,
        font_size=40,
        width=700,
        height=100,
    ),
    spacing=80,
)

spiel.gui.add_menu("Main Menu", main_menu, start=True)
spiel.gui.add_menu(
    "Pause",
    pause_menu,
    background=(0, 0, 0, 180),
    shows_below=True,
)

def score_points(punkte):
    global ball_is_moving, speed
    speed = 500
    ball_is_moving = False
    ball.position = (spiel.width/2, spiel.height/2)
    # Spieler 2 bekommt Punkt
    punkte.text = str(int(punkte.text) + 1)
    sound_glitch.play()

def update(delta_time):
    global ball_is_moving, winner, speed

    if spiel.input.key_just_pressed(g.Key.ESCAPE):
        spiel.gui.open_menu("Pause")
        return

    if winner:
        if spiel.input.just_pressed(g.Key.ENTER):
            reset_game()
        return

    paddle1.position.y += spiel.input.get_axis("p1") * 10
    paddle2.position.y += spiel.input.get_axis("p2") * 10

    for p in [paddle1, paddle2]:
        if p.top > spiel.height:
            p.top = spiel.height
        if p.bottom < 0:
            p.bottom = 0

    if not ball_is_moving and spiel.input.key_just_pressed(g.Key.SPACE):
        ball_is_moving = True
        ball.rotation = -45

    if ball_is_moving:
        ball.move(speed * delta_time)

        if ball.bottom  < 0 or ball.top > spiel.height:
            ball.rotation = -ball.rotation

        if ball.collides_with(paddle1):
            ball.rotation = 180 - ball.rotation
            speed = speed * 1.05
            ball.left = paddle1.right
            sound_beep.play()

        if ball.collides_with(paddle2):
            ball.rotation = 180 - ball.rotation
            speed = speed * 1.05
            ball.right = paddle2.left
            sound_beep.play()


        # Ball aus dem Spielfeld raus
        if ball.right < 0:
            score_points(punkte2)

        if ball.left > spiel.width:
            score_points(punkte1)


        # Gewinn-Kondition programmieren
        if punkte1.text == "7":
            winner = "P1"
        elif punkte2.text == "7":
            winner = "P2"

        if winner:
            win_text.text = winner + " wins!"
            win_text.opacity = 255
            sound_fail.play()
            end_text.opacity = 255

spiel.run("Pong", update=update)
