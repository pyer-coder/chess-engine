def get_bitboards(board_array):
    """
    Converts the 8x8 board array into a dictionary of 64-bit bitboards.
    
    Returns:
        A dict with keys for each piece (e.g., 'wP', 'bK') and 
        aggregate bitboards like 'white_pieces', 'black_pieces', and 'occupied'.
    """
    # Initialize bitboards for all 12 piece types
    piece_types = [
        'wP', 'wN', 'wB', 'wR', 'wQ', 'wK',
        'bP', 'bN', 'bB', 'bR', 'bQ', 'bK'
    ]
    bitboards = {p: 0 for p in piece_types}
    
    # Iterate through the 8x8 board
    # board[0][0] is A8 (Top Left), board[7][7] is H1 (Bottom Right)
    for row in range(8):
        for col in range(8):
            piece = board_array[row][col]
            if piece != "":
                # Calculate bit position (0-63)
                # This mapping treats A1 as bit 0, H8 as bit 63
                # Square index = (7 - row) * 8 + col
                square_index = (7 - row) * 8 + col
                
                # Set the bit at that index
                bitboards[piece] |= (1 << square_index)

    # Generate aggregate bitboards for easier move generation
    bitboards['white_all'] = (
        bitboards['wP'] | bitboards['wN'] | bitboards['wB'] | 
        bitboards['wR'] | bitboards['wQ'] | bitboards['wK']
    )
    bitboards['black_all'] = (
        bitboards['bP'] | bitboards['bN'] | bitboards['bB'] | 
        bitboards['bR'] | bitboards['bQ'] | bitboards['bK']
    )
    bitboards['occupied'] = bitboards['white_all'] | bitboards['black_all']
    bitboards['empty'] = ~bitboards['occupied'] & ((1 << 64) - 1)

    return bitboards

def translate_move(move):
    start, end = move
    rank, file = divmod(start, 8)
    s =  f"{chr(ord('A') + file)}{rank + 1}"
    rank, file = divmod(end, 8)
    e = f"{chr(ord('A') + file)}{rank + 1}"
    return f"{s},{e}"

def print_board(bitboards):
    """Prints a text representation of the board for debugging."""
    board = [["." for _ in range(8)] for _ in range(8)]
    for p_type, bb in bitboards.items():
        if len(p_type) == 2:
            char = p_type[1] if p_type[0] == 'w' else p_type[1].lower()
            temp_bb = bb
            while temp_bb:
                sq = (temp_bb & -temp_bb).bit_length() - 1
                r, c = divmod(sq, 8)
                board[7 - r][c] = char
                temp_bb &= temp_bb - 1
    
    res = "\n  A B C D E F G H\n"
    for i, row in enumerate(board):
        res += f"{8 - i} {' '.join(row)} {8 - i}\n"
    res += "  A B C D E F G H\n"
    return res

def calculate_time_allocation(current_move, time_left, increment):
    """
    Centrally calculates the optimal and maximum time for the next search.
    
    current_move: 1-based move count (e.g. len(gs.history) // 2 + 1)
    time_left: current player's remaining time in seconds
    increment: current player's increment per move in seconds
    """
    if current_move < 15:
        estimated_moves = 40
    elif current_move < 30:
        estimated_moves = 30
    else:
        estimated_moves = 20

    if increment > 0:
        # Increment Games: safer allocation
        optimal_time = (time_left / estimated_moves) + (increment * 0.8)
        max_time = time_left / 2.0
    else:
        # No-Increment Games: avoid flagging
        usable_time = max(0, time_left - 0.5)
        optimal_time = usable_time / estimated_moves
        max_time = usable_time / (estimated_moves * 0.5)

    # Boundaries
    optimal_time = max(optimal_time, 0.1)
    max_time = max(max_time, 0.2)
    
    if optimal_time > max_time:
        optimal_time = max_time

    return optimal_time, max_time

# some code to test the bitboard generation from a board state:
if __name__ == "__main__":
    test_board = [
        ["bR", "bN", "bB", "bQ", "bK", "bB", "bN", "bR"],
        ["bP", "bP", "bP", "bP", "bP", "bP", "bP", "bP"],
        ["", "", "", "", "", "", "", ""],
        ["", "", "", "", "", "", "", ""],
        ["", "", "", "", "", "", "", ""],
        ["", "", "", "", "", "", "", ""],
        ["wP", "wP", "wP", "wP", "wP", "wP", "wP", "wP"],
        ["wR", "wN", "wB", "wQ", "wK", "wB", "wN", "wR"]
    ]
    bitboards = get_bitboards(test_board)
    for piece, bb in bitboards.items():
        print(f"{piece}: {bb:064b}")
