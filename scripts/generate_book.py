import sys
import os
import json

# Add src to path so we can import the engine
sys.path.append(os.path.join(os.path.dirname(__file__), '..', 'src'))

import chess_engine.engine as engine
import chess_engine.engine.process as process
from chess_engine.engine.opening_book import get_position_hash

# Common opening sequences to populate the book (max 1-2 moves)
BOOK_SEQUENCES = {
    # Start position -> respond with standard first moves
    "": ["e2e4", "d2d4", "g1f3", "c2c4"],
    
    # After 1. e4 -> response
    "e2e4": ["e7e5", "c7c5", "e7e6", "c7c6"],
    
    # After 1. d4 -> response
    "d2d4": ["d7d5", "g8f6", "e7e6"],
    
    # 2nd move examples
    "e2e4 e7e5": ["g1f3", "b1c3", "f1c4"],
    "e2e4 c7c5": ["g1f3", "b1c3"],
    "d2d4 d7d5": ["c2c4", "g1f3", "c1f4"],
    "d2d4 g8f6": ["c2c4", "g1f3"],
}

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

def apply_uci_move(gs, uci_str):
    start_file = ord(uci_str[0]) - ord('a')
    start_rank = int(uci_str[1]) - 1
    end_file = ord(uci_str[2]) - ord('a')
    end_rank = int(uci_str[3]) - 1
    start_sq = start_rank * 8 + start_file
    end_sq = end_rank * 8 + end_file
    
    p_type = None
    for k, v in gs.bitboards.items():
        if len(k) == 2 and (v & (1 << start_sq)):
            p_type = k
            break
    if p_type:
        gs.make_move((start_sq, end_sq), p_type)

def main():
    opening_book_data = {}
    
    for seq, responses in BOOK_SEQUENCES.items():
        gs = setup_startpos()
        moves = seq.split()
        for m in moves:
            apply_uci_move(gs, m)
        
        pos_hash = get_position_hash(gs)
        opening_book_data[pos_hash] = responses
        print(f"Added sequence: '{seq}' with hash {pos_hash[:20]}...")

    # Write the dictionary back to the opening_book.py file
    book_file_path = os.path.join(os.path.dirname(__file__), '..', 'src', 'chess_engine', 'engine', 'opening_book.py')
    
    with open(book_file_path, 'r') as f:
        content = f.read()
    
    start_marker = "OPENING_BOOK = {"
    end_marker = "\ndef " # Assume first function starts with def 
    
    start_idx = content.find(start_marker)
    end_idx = content.find(end_marker, start_idx)
    
    if start_idx == -1 or end_idx == -1:
        print("Error: Could not find OPENING_BOOK markers in the file.")
        return

    new_content = (
        content[:start_idx] + 
        f"OPENING_BOOK = {json.dumps(opening_book_data, indent=4)}" + 
        content[end_idx:]
    )
            
    with open(book_file_path, 'w') as f:
        f.write(new_content)
    
    print(f"Successfully updated {book_file_path}")

if __name__ == "__main__":
    main()
