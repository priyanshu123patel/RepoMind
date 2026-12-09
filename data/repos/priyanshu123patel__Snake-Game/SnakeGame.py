import pygame
import random
# import os
pygame.init()

# colors
white = (255, 255, 255)
black = (0, 0, 0)
red = (255, 0, 0)

# game title
screen_width, screen_height = 1200, 600
pygame.display.set_caption("Snake Game")
# pygame.display.update()
clock = pygame.time.Clock()
fps = 60
font = pygame.font.SysFont(None, 55)
gameWindow = pygame.display.set_mode((screen_width, screen_height))


def text_screen(text, color, x, y):
    screen_text = font.render(text, True, color)
    gameWindow.blit(screen_text, [x, y])


def plot_snake(gameWindow, color, snk_list, snake_size):
    for x, y in snk_list:
        pygame.draw.rect(gameWindow, "yellow", [x, y, snake_size, snake_size])


def welcome():
    exit_game = False
    while not exit_game:
        gameWindow.fill((233, 220, 229))
        text_screen("<~~~  WELCOME TO SNAKE GAME  ~~~> ", black,225,200)
        text_screen("Press Space Bar To Play", red, 385, 290)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                exit_game = True
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_SPACE:
                    gameloop()

        pygame.display.update()
        clock.tick(60)

# game loop
def gameloop():
    # game specific var
    exit_game = False
    game_over = False
    velocity_x = 0
    velocity_y = 0
    food_x = random.randint(70, 1180)
    food_y = random.randint(70, 580)
    minyclr = (random.randint(50, 255),random.randint(50, 255),random.randint(50, 255))
    score = 0
    temp=0
    count=0
    init_velocity = 5

    snake_x = 45
    snake_y = 55
    snake_size = 20

    snk_list = []
    snk_length = 1

    with open("highscore.txt", "r") as f:
        hiscore = f.read()
    while not exit_game:
        if game_over:
            with open("highscore.txt", "w") as f:
                f.write(str(hiscore))
            gameWindow.fill((110,110,150))
            score = str(score)
            if temp==1:
                text_screen("!!! HIGH SCORE !!!",red,325,325)
            text_screen("GAME OVER !", red, 450, 225)
            text_screen("Your score is : " + score, black, 425, 275)
            text_screen("PRESS ENTER TO RESTART", "green", 325, 325)

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    exit_game = True

                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_RETURN:
                        gameloop()

        else:
            for event in pygame.event.get():
                temp=0
                if event.type == pygame.QUIT:
                    exit_game = True
                
                # velocity_y = 2
                if event.type == pygame.KEYDOWN:
                    # velocity_y = -2
                    if event.key == pygame.K_RIGHT:
                        velocity_x = 5
                        velocity_y = 0
                    if event.key == pygame.K_LEFT:
                        velocity_x = -5
                        velocity_y = 0
                    if event.key == pygame.K_UP:
                        velocity_y = -5
                        velocity_x = 0
                    if event.key == pygame.K_DOWN:
                        velocity_y = 5
                        velocity_x = 0
                    if event.key == pygame.K_q:
                        score+= 10
                    if event.key == pygame.K_p:
                        score-= 10
            snake_x += velocity_x
            snake_y += velocity_y

            if abs(snake_x - food_x) < 10 and abs(snake_y - food_y) < 10:
                food_x = random.randint(70, 1180)
                food_y = random.randint(70, 580)
                snk_length += 5
                count+=1
                score += count
                minyclr = (random.randint(50, 255),random.randint(50, 255),random.randint(50, 255))
                if score > int(hiscore):
                    temp=1
                    hiscore = score

            gameWindow.fill(black)
            text_screen("Score : " + str(score) + "  High score : " + str(hiscore), (100,50,200), 10, 20)
            pygame.draw.rect(gameWindow, minyclr, (food_x, food_y, snake_size, snake_size))

            head = []
            head.append(snake_x)
            head.append(snake_y)
            snk_list.append(head)
            if (len(snk_list) > snk_length):
                del snk_list[0]

            if head in snk_list[:-1]:
                game_over = True

            if snake_x >= screen_width or snake_x <= 0 or snake_y >= screen_height or snake_y <= 0:
                game_over = True

            # pygame.draw.rect(gameWindow, black, (snake_x , snake_y,snake_size,snake_size))
            plot_snake(gameWindow, red, snk_list, snake_size)

        pygame.display.update()
        clock.tick(fps)

    pygame.quit()
    # print("score : ",score*10)
    quit()


welcome()