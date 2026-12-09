# Snake Game

A classic Snake game implementation built with Python and Pygame. Guide your snake to eat food, grow longer, and achieve the highest score possible!

## Features

- **Classic Gameplay** - Navigate the snake to eat food and grow
- **High Score Tracking** - Automatically saves and displays your best score
- **Increasing Difficulty** - As you eat more food, the snake gets longer
- **Colorful Graphics** - Dynamic food colors and game objects
- **Score Counter** - Real-time score display with high score tracking
- **Welcome Screen** - Start screen with easy launch
- **Game Over Detection** - Handles collisions with walls and self

## How to Play

### Prerequisites
- Python 3.x
- Pygame library

### Installation

1. Navigate to the SnakeGame folder:
   ```bash
   cd SnakeGame
   ```

2. Install required dependencies:
   ```bash
   pip install pygame
   ```

### Running the Game

Execute the game with:
```bash
python SnakeGame.py
```

## Controls

| Key | Action |
|-----|--------|
| **←** (Left Arrow) | Move snake left |
| **→** (Right Arrow) | Move snake right |
| **↑** (Up Arrow) | Move snake up |
| **↓** (Down Arrow) | Move snake down |
| **SPACE** | Start game from welcome screen |
| **ENTER** | Restart after game over |
| **Q** | Add 10 points (debug key) |
| **P** | Subtract 10 points (debug key) |

## Game Rules

1. **Objective**: Eat the colored food squares to grow your snake and increase your score
2. **Growing**: Each food eaten adds 5 segments to your snake
3. **Scoring**: You earn points equal to the count of food eaten (progressive scoring)
4. **Game Over**: Triggered when:
   - Snake collides with itself
   - Snake goes outside the game boundaries (walls)
5. **High Score**: Game tracks and displays your highest score across sessions
6. **Random Colors**: Food appears in random colors each time it's eaten

## Game Features

### Screen Dimensions
- **Width**: 1200 pixels
- **Height**: 600 pixels
- **FPS**: 60 frames per second

### Snake Specifications
- **Size**: 20x20 pixels per segment
- **Color**: Yellow
- **Initial Position**: (45, 55)
- **Initial Length**: 1 segment

### Food
- **Size**: 20x20 pixels
- **Color**: Random RGB values (50-255 range)
- **Spawn Area**: Between coordinates (70, 70) and (1180, 580)

## Files

- **SnakeGame.py** - Main game file with all game logic
- **highscore.txt** - Stores the highest score achieved (auto-created on first run)

## Game Flow

1. **Welcome Screen** → Press SPACE to start
2. **Game Loop** → Navigate and eat food
3. **Game Over** → View final score and high score
4. **Restart** → Press ENTER to play again

## Visual Elements

- **Background**: Black during gameplay
- **Welcome Screen**: Light pink (233, 220, 229)
- **Game Over Screen**: Light blue (110, 110, 150)
- **UI Text**: Black and red colors
- **Snake**: Yellow segments
- **Food**: Random colors for each spawn
- **HUD**: Score and high score displayed in purple

## Code Structure

### Main Functions

- **`welcome()`** - Displays welcome screen and handles game start
- **`gameloop()`** - Main game loop handling all game logic
- **`plot_snake()`** - Renders the snake on screen
- **`text_screen()`** - Displays text on the game window

### Key Variables

- `snk_list` - List storing snake segment positions
- `snk_length` - Current number of segments
- `score` - Current game score
- `hiscore` - High score from file
- `velocity_x`, `velocity_y` - Snake movement direction and speed

## Tips & Tricks

- The snake moves at 5 pixels per frame, making movement smooth and predictable
- Plan your path to avoid getting trapped by your own body
- The game detects collisions with food when the snake is within 10 pixels
- Your high score is automatically saved after each game session

## Debug Features

- **Q Key**: Add 10 points (useful for testing scoring system)
- **P Key**: Subtract 10 points (test score reduction)

## Technical Details

- **Language**: Python 3
- **Library**: Pygame
- **Game Loop Frequency**: 60 FPS
- **Collision Detection**: Pixel-based proximity check
- **Score Persistence**: File-based storage in `highscore.txt`

## Learning Concepts

This project demonstrates:
- Event-driven programming
- Game loop architecture
- Collision detection
- File I/O operations
- List-based data structures
- Graphics rendering with Pygame
- State management (welcome, playing, game over)

## Notes

- The highscore.txt file is created automatically on first run
- Snake direction changes are applied on the next frame
- Score calculation increases with each food eaten (progressive multiplier)
- The snake continuously moves in the last given direction

## Have Fun!

Enjoy playing the Snake Game! Try to beat your high score and master the controls. Good luck!
