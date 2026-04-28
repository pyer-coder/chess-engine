import sys
import chess_engine.engine as engine
import chess_engine.engine.process as process

def uci_loop():
    gs = None
    depth = 5

    while True:
        line = sys.stdin.readline()
        if not line:
            break
        
        line = line.strip()
        parts = line.split()
        if not parts:
            continue

        cmd = parts[0]

        if cmd == "uci":
            print("id name MyChessEngine")
            print("id author GeminiCLI")
            print("uciok")
            sys.stdout.flush()

        elif cmd == "isready":
            print("readyok")
            sys.stdout.flush()

        elif cmd == "ucinewgame":
            # Reset engine state if needed
            engine.TRANSPOSITION_TABLE.clear()
            engine.HISTORY_TABLE.clear()

        elif cmd == "position":
            # Handle 'position startpos moves ...' or 'position fen ...'
            if parts[1] == "startpos":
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
                gs = engine.GameState(bitboards)
                
                if "moves" in parts:
                    idx = parts.index("moves")
                    for move_str in parts[idx+1:]:
                        # Parse move_str like 'e2e4'
                        apply_uci_move(gs, move_str)
            
            elif parts[1] == "fen":
                # FEN parsing would go here. For now, we support startpos primarily.
                pass

        elif cmd == "go":
            if gs is None:
                continue
            
            # Default time management
            optimal_time = 1.0
            max_time = 10.0
            
            # Parse time parameters
            try:
                # Basic UCI time management:
                # optimal_time = (time / 20) + (inc * 0.8)
                # max_time = (time / 2)
                if "wtime" in parts and gs.current_turn == 'white':
                    wtime = int(parts[parts.index("wtime") + 1]) / 1000.0
                    winc = int(parts[parts.index("winc") + 1]) / 1000.0 if "winc" in parts else 0
                    optimal_time = (wtime / 20.0) + (winc * 0.8)
                    max_time = wtime / 2.0
                elif "btime" in parts and gs.current_turn == 'black':
                    btime = int(parts[parts.index("btime") + 1]) / 1000.0
                    binc = int(parts[parts.index("binc") + 1]) / 1000.0 if "binc" in parts else 0
                    optimal_time = (btime / 20.0) + (binc * 0.8)
                    max_time = btime / 2.0
                
                if "movetime" in parts:
                    max_time = int(parts[parts.index("movetime") + 1]) / 1000.0
                    optimal_time = max_time * 0.9
            except:
                pass

            # Search
            move_data, score = engine.get_best_move(gs, 15, optimal_time=optimal_time, max_time=max_time)
            if move_data:
                move, p_type = move_data
                start, end = move
                uci_move = translate_to_uci(start) + translate_to_uci(end)
                if p_type.endswith('P') and (end // 8 == 0 or end // 8 == 7):
                    uci_move += 'q'
                print(f"bestmove {uci_move}")
            sys.stdout.flush()

        elif cmd == "quit":
            break

def apply_uci_move(gs, move_str):
    """Parses a UCI move string like 'e2e4' and applies it to the GameState."""
    start_file = ord(move_str[0]) - ord('a')
    start_rank = int(move_str[1]) - 1
    end_file = ord(move_str[2]) - ord('a')
    end_rank = int(move_str[3]) - 1
    
    start_sq = start_rank * 8 + start_file
    end_sq = end_rank * 8 + end_file
    
    # Find piece type at start_sq
    p_type = None
    for k, v in gs.bitboards.items():
        if len(k) == 2 and (v & (1 << start_sq)):
            p_type = k
            break
    
    if p_type:
        gs.make_move((start_sq, end_sq), p_type)

def translate_to_uci(sq_idx):
    rank, file = divmod(sq_idx, 8)
    return f"{chr(ord('a') + file)}{rank + 1}"

if __name__ == "__main__":
    uci_loop()
