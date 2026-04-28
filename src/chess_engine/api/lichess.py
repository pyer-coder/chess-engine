import requests
import json
import threading
import sys
import os
from dotenv import load_dotenv

import chess_engine.engine as engine
import chess_engine.engine.process as process

# Configuration
load_dotenv()

API_URL = "https://lichess.org/api"
TOKEN = os.getenv("LICHESS_TOKEN")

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
    print("Listening for Lichess events...")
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
    
    # Handle piece type and promotion
    p_type = None
    for k, v in gs.bitboards.items():
        if len(k) == 2 and (v & (1 << start_sq)):
            p_type = k
            break
    
    if p_type:
        gs.make_move((start_sq, end_sq), p_type)
        # If it was a promotion, the move_str will have 5 chars, e.g., 'e7e8q'
        if len(move_str) == 5:
            promo_piece = move_str[4].upper()
            my_prefix = p_type[0]
            # Remove the default queen from make_move and add the correct piece
            # Actually make_move already adds a Queen by default for pawn promotion
            # We only need to change it if it's NOT a Queen.
            if promo_piece != 'Q':
                gs.bitboards[my_prefix + 'Q'] &= ~(1 << end_sq)
                gs.bitboards[my_prefix + promo_piece] |= (1 << end_sq)
    
    # GS.make_move already calls _update_occupancy, but let's be safe 
    # if it's reused or modified.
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
    # Reconstruct game state from startpos
    gs = setup_startpos()
    for m in moves_list:
        apply_uci_move(gs, m)
    
    if gs.current_turn == color:
        # Time Management: target ~5% of remaining time + increment
        my_time = wtime if color == 'white' else btime
        my_inc = winc if color == 'white' else binc
        
        # Convert ms to seconds
        my_time_s = my_time / 1000.0
        my_inc_s = my_inc / 1000.0
        my_inc_f = (5 - my_inc_s) * (my_time_s / 20.0)
        
        optimal_time = min((my_time_s / 20.0) + (my_inc_s * 0.8), my_time_s / 40)
        max_time = (my_time_s / 1.5) - my_inc_s

        optimal_time = min(optimal_time, max_time)
        
        # Ensure minimum thinking time
        optimal_time = max(optimal_time, 0.1)
        max_time = max(max_time, 0.2)

        print(f"[*] Engine is analyzing. Optimal: {optimal_time:.2f}s | Max: {max_time:.2f}s...")
        
        # Iterative deepening with soft TM
        move_data, score = engine.get_best_move(gs, 15, optimal_time=optimal_time, max_time=max_time)
        
        if move_data:
            # ... (existing code)
            move, p_type = move_data
            start, end = move
            uci_move = translate_to_uci(start) + translate_to_uci(end)
            
            if p_type.endswith('P') and (end // 8 == 0 or end // 8 == 7):
                uci_move += 'q'

            print(f"[!] Analysis Complete: Move {uci_move} selected with a perceived score of {score}.")
            
            headers = {'Authorization': f'Bearer {TOKEN}'}
            resp = requests.post(f"{API_URL}/bot/game/{game_id}/move/{uci_move}", headers=headers)
            if resp.status_code != 200:
                print(f"[X] Error posting move to Lichess: {resp.text}")
        else:
            print(f"[?] No legal moves found for {color}. Current turn in GS: {gs.current_turn}")
            print(f"[*] Move list: {moves_list}")
            print("[*] Current Board State:")
            print(process.print_board(gs.bitboards))
            print("[*] Bitboard Status:")
            for k, v in gs.bitboards.items():
                if isinstance(v, int):
                    print(f"  {k:10}: {v:064b} ({v})")
            sys.stdout.flush()

if __name__ == "__main__":
    if TOKEN == "YOUR_TOKEN_HERE":
        print("Please set your Lichess API token in the script or LICHESS_TOKEN env var.")
    else:
        listen_to_events()
