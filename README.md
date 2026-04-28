# ChessEngine

A bitboard-based chess engine implemented in Python, featuring a Negamax search with alpha-beta pruning, transposition tables, and support for UCI and Lichess protocols.

## Features

- **Bitboard Engine:** High-performance board representation and move generation.
- **Search Algorithms:** Negamax with Alpha-Beta pruning, Quiescence search, Iterative Deepening, and Aspiration Windows.
- **Move Ordering:** MVV-LVA, Killer moves, and History heuristic.
- **Evaluation:** Tapered evaluation with material and Piece-Square Tables (PST).
- **Opening Book:** Lightweight deterministic opening book for faster early-game responses.
- **UCI Support:** Compatible with standard chess GUIs like Arena, Cute Chess, or Fritz.
- **Lichess Bot:** Built-in support for playing on Lichess as a bot.
- **Flask API:** Optional REST API for remote move calculations.

## Project Structure

```text
ChessEngine/
├── src/
│   └── chess_engine/
│       ├── engine/         # Core engine logic (GameState, Search, Eval)
│       └── api/            # Interfaces (UCI, Lichess, Flask)
├── tests/                  # Unit tests
├── docs/                   # Documentation
├── pyproject.toml          # Project configuration
└── requirements.txt        # Dependencies
```

## Installation

1. Clone the repository:
   ```bash
   git clone https://github.com/user/ChessEngine.git
   cd ChessEngine
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Install the package in editable mode:
   ```bash
   pip install -e .
   ```

## Usage

### UCI Mode
To use the engine with a chess GUI, point it to the `chess-uci` command or run:
```bash
python -m chess_engine.api.uci
```

### Lichess Bot
1. Create a `.env` file in the root with your Lichess API token:
   ```text
   LICHESS_TOKEN=your_token_here
   ```
2. Run the bot:
   ```bash
   chess-lichess
   ```

### Flask API
To start the REST API server:
```bash
chess-host
```

## Testing
Run the test suite to ensure everything is working correctly:
```bash
export PYTHONPATH=$PYTHONPATH:$(pwd)/src
python -m unittest discover tests
```

## License
MIT License
