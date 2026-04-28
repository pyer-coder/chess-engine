import requests
import os
import argparse
import sys
from flask import Flask, request, jsonify

import chess_engine.engine.process as process
import chess_engine.engine as engine

# Try to import C++ engine
CPP_ENGINE_AVAILABLE = False
try:
    import chess_engine.cpp_engine as cpp_engine
    CPP_ENGINE_AVAILABLE = True
except ImportError:
    pass

app = Flask(__name__)

# Configuration
ORCHESTRATOR_URL = os.getenv("ORCHESTRATOR_URL")
MY_ADDRESS = "localhost"
MY_PORT = 4002
MY_PATH = "/"

ENGINE_CHOICE = 'cpp'

@app.route('/move', methods=['POST'])
def move():
    """
    The orchestrator calls this endpoint when it is this player's turn.
    """
    data = request.json
    
    board = data.get('board')
    turn = data.get('turn')
    move_index = data.get('moveIndex')
    last_error = data.get('lastError')
    time_left = data.get('remainingTimeSeconds')[turn]
    
    if last_error:
        print(f"Warning: Last move was invalid. Error: {last_error}")

    bitboards = process.get_bitboards(board)
    gs = engine.GameState(bitboards)
    gs.current_turn = turn

    # Standard time allocation logic
    optimal_time, max_time = process.calculate_time_allocation(move_index // 2 + 1, time_left, 0)
    
    use_cpp = (ENGINE_CHOICE == 'cpp' and CPP_ENGINE_AVAILABLE)
    if use_cpp:
        cpp_gs = cpp_engine.GameState(gs.bitboards, gs.castling_rights, gs.en_passant_sq)
        cpp_gs.current_turn = 0 if gs.current_turn == 'white' else 1
        move_data, score = cpp_engine.get_best_move(cpp_gs, 15, optimal_time, max_time)
        move, p_type = move_data
    else:
        (move, p_type), score = engine.get_best_move(gs, 15, optimal_time=optimal_time, max_time=max_time)

    print(f"Turn {move_index} ({score}) [{ENGINE_CHOICE}]: Playing {p_type} - {process.translate_move(move)}")
    
    return process.translate_move(move)

def register_with_orchestrator():
    """
    Tries to register this server with the orchestrator on startup.
    """
    registration_data = {
        "address": MY_ADDRESS,
        "port": MY_PORT,
        "path": MY_PATH
    }
    try:
        response = requests.post(f"{ORCHESTRATOR_URL}/players/register", json=registration_data)
        if response.status_code == 201:
            player_id = response.json().get('playerId')
            print(f"Successfully registered! Player ID: {player_id}")
        else:
            print(f"Failed to register: {response.text}")
    except Exception:
        print("Could not connect to Orchestrator.")

def start_host():
    register_with_orchestrator()
    app.run(host='0.0.0.0', port=MY_PORT)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description="Host interface for MyChessEngine")
    parser.add_argument("--engine", choices=['cpp', 'py'], default='cpp', help="Engine implementation to use")
    args = parser.parse_args()
    
    ENGINE_CHOICE = args.engine
    if ENGINE_CHOICE == 'cpp' and not CPP_ENGINE_AVAILABLE:
        print("C++ engine not available, falling back to Python engine.", file=sys.stderr)
        ENGINE_CHOICE = 'py'

    start_host()
