import requests
import os
from flask import Flask, request, jsonify

import chessengine.engine.process as process
import chessengine.engine as engine

app = Flask(__name__)

# Configuration
ORCHESTRATOR_URL = os.getenv("ORCHESTRATOR_URL")
MY_ADDRESS = "localhost"
MY_PORT = 4002
MY_PATH = "/"

@app.route('/move', methods=['POST'])
def move():
    """
    The orchestrator calls this endpoint when it is this player's turn.
    """
    data = request.json
    
    # Extracting useful info from the request
    board = data.get('board')
    turn = data.get('turn')
    move_index = data.get('moveIndex')
    last_error = data.get('lastError')
    time = data.get('remainingTimeSeconds')[turn]
    
    if last_error:
        print(f"Warning: Last move was invalid. Error: {last_error}")

    bitboards = process.get_bitboards(board)
    gs = engine.GameState(bitboards)
    gs.current_turn = turn
    (move, p_type), score = engine.get_best_move(gs, 15, optimal_time=3.0, max_time=20.0)

    print(f"Turn {move_index} ({score}): Playing {p_type} - {process.translate_move(move)}")
    
    # The contract requires plain text in "FROM,TO" format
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
    except requests.exceptions.ConnectionError:
        print("Could not connect to Orchestrator. Is it running on port 3000?")

if __name__ == '__main__':
    # We register right before starting the server
    # Note: In a production environment, you might do this via a separate script
    register_with_orchestrator()
    
    app.run(host='0.0.0.0', port=MY_PORT)