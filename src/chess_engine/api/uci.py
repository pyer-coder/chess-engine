import sys
import argparse
import chess_engine.engine as engine
import chess_engine.engine.process as process

# Try to import C++ engine
CPP_ENGINE_AVAILABLE = False
try:
    import chess_engine.cpp_engine as cpp_engine
    CPP_ENGINE_AVAILABLE = True
except ImportError:
    pass

def uci_loop(engine_choice='cpp'):
    gs = None
    depth = 15
    
    use_cpp = (engine_choice == 'cpp' and CPP_ENGINE_AVAILABLE)
    if engine_choice == 'cpp' and not CPP_ENGINE_AVAILABLE:
        print("info string C++ engine not available, falling back to Python engine", file=sys.stderr)
        use_cpp = False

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
            engine_name = "MyChessEngine (C++)" if use_cpp else "MyChessEngine (Python)"
            print(f"id name {engine_name}")
            print("id author GeminiCLI")
            print("uciok")
            sys.stdout.flush()

        elif cmd == "isready":
            print("readyok")
            sys.stdout.flush()

        elif cmd == "ucinewgame":
            if not use_cpp:
                engine.TRANSPOSITION_TABLE.clear()
                engine.HISTORY_TABLE.clear()
            else:
                # C++ engine might need reset if we exposed it, but current bindings
                # don't persist state between get_best_move calls except TT.
                # Actually, in bindings.cpp, TT is global.
                pass

        elif cmd == "position":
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
                        apply_uci_move(gs, move_str)
            
            elif parts[1] == "fen":
                # FEN parsing would go here.
                pass

        elif cmd == "go":
            if gs is None:
                continue
            
            optimal_time = 1.0
            max_time = 10.0
            
            try:
                current_move = len(gs.history) // 2 + 1
                if "wtime" in parts and gs.current_turn == 'white':
                    wtime = int(parts[parts.index("wtime") + 1]) / 1000.0
                    winc = int(parts[parts.index("winc") + 1]) / 1000.0 if "winc" in parts else 0
                    optimal_time, max_time = process.calculate_time_allocation(current_move, wtime, winc)
                elif "btime" in parts and gs.current_turn == 'black':
                    btime = int(parts[parts.index("btime") + 1]) / 1000.0
                    binc = int(parts[parts.index("binc") + 1]) / 1000.0 if "binc" in parts else 0
                    optimal_time, max_time = process.calculate_time_allocation(current_move, btime, binc)
                
                if "movetime" in parts:
                    max_time = int(parts[parts.index("movetime") + 1]) / 1000.0
                    optimal_time = max_time * 0.9
            except:
                pass

            if use_cpp:
                # Convert Python GameState to C++ GameState
                cpp_gs = cpp_engine.GameState(gs.bitboards, gs.castling_rights, gs.en_passant_sq)
                cpp_gs.current_turn = 0 if gs.current_turn == 'white' else 1
                
                move_data, score = cpp_engine.get_best_move(cpp_gs, 15, optimal_time, max_time)
                if move_data and move_data[0] is not None:
                    (start, end), p_type = move_data
                    uci_move = translate_to_uci(start) + translate_to_uci(end)
                    if p_type.endswith('P') and (end // 8 == 0 or end // 8 == 7):
                        uci_move += 'q'
                    print(f"bestmove {uci_move}")
            else:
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
    parser = argparse.ArgumentParser(description="UCI interface for MyChessEngine")
    parser.add_argument("--engine", choices=['cpp', 'py'], default='cpp', help="Engine implementation to use")
    args = parser.parse_args()
    uci_loop(engine_choice=args.engine)
