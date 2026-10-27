import g

spiel = g.Game(1280, 720)

font = spiel.resources.load_font("retro_pong.ttf")

spiel.add_line((spiel.width/2, 0), (spiel.width/2, spiel.height), (150, 150, 150), 10)
# x, y, width, height, color
paddle1 = spiel.add_rect(40, spiel.height/2, 25, 120, g.colors.WHITE, collider=True)
# paddle 2
paddle2 = spiel.add_rect(spiel.width-40, spiel.height /2, 25, 120, g.colors.WHITE, collider=True)
ball = spiel.add_circle(spiel.width/2, spiel.height/2, 15, g.colors.WHITE, collider=True)

punkte1 = spiel.add_text(spiel.width/2 - 100, spiel.height-30, "0", font=font, font_size=60, color=(150,150,150))
punkte2 = spiel.add_text(spiel.width/2 + 100, spiel.height-30, "0", font=font, font_size=60, color=(150,150,150))
win_text = spiel.add_text(spiel.width/2 , spiel.height/2, "P1 wins!", font=font, font_size=120, color=(150, 150, 150))
win_text = win_text.require_component(g.TextRenderer)
win_text.opacity = 0

punkte1 = punkte1.require_component(g.TextRenderer)
punkte2 = punkte2.require_component(g.TextRenderer)


spiel.input.bind_axis("p1", g.Key.S, g.Key.W)
spiel.input.bind_axis("p2", g.Key.DOWN, g.Key.UP)

ball_is_moving = False
winner = None

def update(delta_time):
    global ball_is_moving, winner

    if winner:
        return

    paddle1.position.y += spiel.input.get_axis("p1") * 10
    paddle2.position.y += spiel.input.get_axis("p2") * 10

    for p in [paddle1, paddle2]:
        if p.top > spiel.height:
            p.top = spiel.height
        if p.bottom < 0:
            p.bottom = 0

    if spiel.input.key_just_pressed(g.Key.SPACE):
        ball_is_moving = True
        ball.rotation = -45

    if ball_is_moving:
        ball.move(500 * delta_time)

        if ball.bottom  < 0 or ball.top > spiel.height:
            ball.rotation = -ball.rotation

        if ball.collides_with(paddle1) or ball.collides_with(paddle2):
            ball.rotation = 180 - ball.rotation

        # Ball aus dem Spielfeld raus
        if ball.right < 0:
            ball_is_moving = False
            ball.position = (spiel.width/2, spiel.height/2)
            # Spieler 2 bekommt Punkt
            punkte2.text = str(int(punkte2.text) + 1)

        if ball.left > spiel.width:
            ball_is_moving = False
            ball.position = (spiel.width/2, spiel.height/2)
            # Spieler 1 bekommt Punkt
            punkte1.text = str(int(punkte1.text) + 1)


        # Gewinn-Kondition programmieren
        if punkte1.text == "11":
            winner = "P1"
            win_text.text = "P1 wins!"
            win_text.opacity = 255

        if punkte2.text == "11":
            winner = "P2"
            win_text.text = "P2 wins!"
            win_text.opacity = 255



    

spiel.run("Pong", update=update)
