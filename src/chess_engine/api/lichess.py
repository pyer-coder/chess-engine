import requests
import json
import threading
import sys
import os
import argparse
from dotenv import load_dotenv

import chess_engine.engine as engine
import chess_engine.engine.process as process

# Try to import C++ engine
CPP_ENGINE_AVAILABLE = False
try:
    import chess_engine.cpp_engine as cpp_engine
    CPP_ENGINE_AVAILABLE = True
except ImportError:
    pass

# Configuration
load_dotenv()

API_URL = "https://lichess.org/api"
TOKEN = os.getenv("LICHESS_TOKEN")

ENGINE_CHOICE = 'cpp'

def get_my_id():
    headers = {'Authorization': f'Bearer {TOKEN}'}
    try:
        response = requests.get(f"{API_URL}/account", headers=headers)
        if response.status_code != 200:
            print(f"Error fetching account info: {response.text}")
            return None
        return response.json().get('id')
    except Exception as e:
        print(f"Connection error: {e}")
        return None

def listen_to_events():
    print(f"Listening for Lichess events (Engine: {ENGINE_CHOICE})...")
    headers = {'Authorization': f'Bearer {TOKEN}'}
    try:
        response = requests.get(f"{API_URL}/stream/event", headers=headers, stream=True)
        if response.status_code == 401:
            print("Error: Unauthorized. Please check your Lichess token.")
            return

        for line in response.iter_lines():
            if line:
                event = json.loads(line.decode('utf-8'))
                if 'error' in event:
                    print(f"Lichess API Error: {event['error']}")
                    break
                
                if event.get('type') == 'challenge':
                    challenge_id = event['challenge']['id']
                    print(f"Received challenge: {challenge_id}")
                    if event['challenge']['rated'] == False:
                        accept_challenge(challenge_id)
                    else:
                        print("Ignoring rated challenge.")
                elif event.get('type') == 'gameStart':
                    game_id = event['game']['id']
                    print(f"Game starting: {game_id}")
                    # Clear engine state for new game
                    if ENGINE_CHOICE == 'py':
                        engine.TRANSPOSITION_TABLE.clear()
                        engine.HISTORY_TABLE.clear()
                        engine.KILLER_MOVES = [[None, None] for _ in range(64)]
                    threading.Thread(target=play_game, args=(game_id,)).start()
    except Exception as e:
        print(f"Event stream error: {e}")

def accept_challenge(challenge_id):
    headers = {'Authorization': f'Bearer {TOKEN}'}
    requests.post(f"{API_URL}/challenge/{challenge_id}/accept", headers=headers)

def setup_startpos():
    board_array = [
        ["bR", "bN", "bB", "bQ", "bK", "bB", "bN", "bR"],
        ["bP", "bP", "bP", "bP", "bP", "bP", "bP", "bP"],
        ["", "", "", "", "", "", "", ""],
        ["", "", "", "", "", "", "", ""],
        ["", "", "", "", "", "", "", ""],
        ["", "", "", "", "", "", "", ""],
        ["wP", "wP", "wP", "wP", "wP", "wP", "wP", "wP"],
        ["wR", "wN", "wB", "wQ", "wK", "wB", "wN", "wR"]
    ]
    bitboards = process.get_bitboards(board_array)
    return engine.GameState(bitboards)

def apply_uci_move(gs, move_str):
    start_file = ord(move_str[0]) - ord('a')
    start_rank = int(move_str[1]) - 1
    end_file = ord(move_str[2]) - ord('a')
    end_rank = int(move_str[3]) - 1
    start_sq = start_rank * 8 + start_file
    end_sq = end_rank * 8 + end_file
    
    p_type = None
    for k, v in gs.bitboards.items():
        if len(k) == 2 and (v & (1 << start_sq)):
            p_type = k
            break
    
    if p_type:
        gs.make_move((start_sq, end_sq), p_type)
        if len(move_str) == 5:
            promo_piece = move_str[4].upper()
            my_prefix = p_type[0]
            if promo_piece != 'Q':
                gs.bitboards[my_prefix + 'Q'] &= ~(1 << end_sq)
                gs.bitboards[my_prefix + promo_piece] |= (1 << end_sq)
    
    gs._update_occupancy()

def translate_to_uci(sq_idx):
    rank, file = divmod(sq_idx, 8)
    return f"{chr(ord('a') + file)}{rank + 1}"

def play_game(game_id):
    headers = {'Authorization': f'Bearer {TOKEN}'}
    response = requests.get(f"{API_URL}/bot/game/stream/{game_id}", headers=headers, stream=True)
    
    my_id = get_my_id()
    color = None

    for line in response.iter_lines():
        if line:
            state = json.loads(line.decode('utf-8'))
            
            if state['type'] == 'gameFull':
                color = 'white' if state['white'].get('id') == my_id else 'black'
                moves_list = state['state']['moves'].split()
                wtime = state['state'].get('wtime')
                btime = state['state'].get('btime')
                winc = state['state'].get('winc')
                binc = state['state'].get('binc')
                handle_state(game_id, moves_list, color, wtime, btime, winc, binc)
            
            elif state['type'] == 'gameState':
                moves_list = state['moves'].split()
                wtime = state.get('wtime')
                btime = state.get('btime')
                winc = state.get('winc')
                binc = state.get('binc')
                handle_state(game_id, moves_list, color, wtime, btime, winc, binc)

def handle_state(game_id, moves_list, color, wtime, btime, winc, binc):
    gs = setup_startpos()
    for m in moves_list:
        apply_uci_move(gs, m)
    
    if gs.current_turn == color:
        my_time = wtime if color == 'white' else btime
        my_inc = winc if color == 'white' else binc
        my_time_s = my_time / 1000.0
        my_inc_s = my_inc / 1000.0
        current_move = len(gs.history) // 2 + 1
        optimal_time, max_time = process.calculate_time_allocation(current_move, my_time_s, my_inc_s)

        print(f"[*] Engine is analyzing. Optimal: {optimal_time:.2f}s | Max: {max_time:.2f}s...")
        
        use_cpp = (ENGINE_CHOICE == 'cpp' and CPP_ENGINE_AVAILABLE)
        if use_cpp:
            cpp_gs = cpp_engine.GameState(gs.bitboards, gs.castling_rights, gs.en_passant_sq)
            cpp_gs.current_turn = 0 if gs.current_turn == 'white' else 1
            move_data, score = cpp_engine.get_best_move(cpp_gs, 18, optimal_time, max(0.1, max_time - 1))
        else:
            move_data, score = engine.get_best_move(gs, 10, optimal_time=optimal_time, max_time=max(0.1, max_time - 1))
        
        if move_data and move_data[0] is not None:
            (start, end), p_type = move_data
            uci_move = translate_to_uci(start) + translate_to_uci(end)
            if p_type.endswith('P') and (end // 8 == 0 or end // 8 == 7):
                uci_move += 'q'

            print(f"[!] Analysis Complete: Move {uci_move} selected with a perceived score of {score}.")
            headers = {'Authorization': f'Bearer {TOKEN}'}
            resp = requests.post(f"{API_URL}/bot/game/{game_id}/move/{uci_move}", headers=headers)
            if resp.status_code != 200:
                print(f"[X] Error posting move to Lichess: {resp.text}")
        else:
            print(f"[?] No legal moves found for {color}.")
            sys.stdout.flush()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Lichess Bot interface for MyChessEngine")
    parser.add_argument("--engine", choices=['cpp', 'py'], default='cpp', help="Engine implementation to use")
    args = parser.parse_args()
    
    ENGINE_CHOICE = args.engine
    if ENGINE_CHOICE == 'cpp' and not CPP_ENGINE_AVAILABLE:
        print("C++ engine not available, falling back to Python engine.")
        ENGINE_CHOICE = 'py'

    if TOKEN == "YOUR_TOKEN_HERE" or not TOKEN:
        print("Please set your Lichess API token in the script or LICHESS_TOKEN env var.")
    else:
        listen_to_events()
