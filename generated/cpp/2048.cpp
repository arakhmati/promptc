// C++ implementation of 2048.prompt. Tk handles display and input only.
#include <array>
#include <cstdint>
#include <filesystem>
#include <iostream>
#include <optional>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>
#ifdef _WIN32
#include <process.h>
#else
#include <unistd.h>
#endif

using Tile = std::uint64_t;
constexpr Tile WIN_TILE = 2048;
struct Board {
    std::array<std::array<Tile, 4>, 4> cells{};
    auto& at(int i) { return cells[i / 4][i % 4]; }
    auto at(int i) const { return cells[i / 4][i % 4]; }
};
struct Direction { std::string value; };
struct MoveResult { Board board; bool changed; Tile score_delta; };
struct GameState { Board board; Tile score; bool continued; };

MoveResult slide(const Board& board, const Direction& direction) {
    const auto& edge = direction.value;
    const bool vertical = edge == "up" || edge == "down";
    const bool reverse = edge == "right" || edge == "down";
    Board next;
    Tile score = 0;
    for (int lane = 0; lane < 4; ++lane) {
        auto index = [=](int i) {
            const int j = reverse ? 3 - i : i;
            return vertical ? 4 * j + lane : 4 * lane + j;
        };
        // Read from the destination edge first. Skip both inputs of every merge.
        std::array<Tile, 4> tiles{};
        int size = 0;
        for (int i = 0; i < 4; ++i)
            if (Tile tile = board.at(index(i))) tiles[size++] = tile;
        int out = 0;
        for (int i = 0; i < size; ++i) {
            Tile tile = tiles[i];
            if (i + 1 < size && tiles[i + 1] == tile) {
                ++i;
                tile *= 2;
                score += tile;
            }
            next.at(index(out++)) = tile;
        }
    }
    return {next, next.cells != board.cells, score};
}

struct Random {
    std::mt19937_64 engine;
    std::optional<std::vector<std::pair<std::size_t, double>>> script;
    std::size_t used = 0;

    explicit Random(Tile seed) : engine(seed) {}
    std::pair<std::size_t, double> pick(std::size_t size) {
        if (script) return script->at(used++);
        auto i = std::uniform_int_distribution<std::size_t>(0, size - 1)(engine);
        return {i, std::generate_canonical<double, 53>(engine)};
    }
};

Board spawn(Board board, Random& rng) {
    std::vector<int> empty;
    for (int i = 0; i < 16; ++i) if (!board.at(i)) empty.push_back(i);
    if (!empty.empty()) {
        auto [index, draw] = rng.pick(empty.size());
        board.at(empty.at(index)) = draw < 0.9 ? 2 : 4;
    }
    return board;
}

GameState reset(Random& rng) {
    return {spawn(spawn(Board{}, rng), rng), 0, false};
}

std::string status(const GameState& state) {
    if (!state.continued)
        for (int i = 0; i < 16; ++i) if (state.board.at(i) >= WIN_TILE) return "won";
    for (auto edge : {"left", "right", "up", "down"})
        if (slide(state.board, {edge}).changed) return "playing";
    return "lost";
}

GameState move(const GameState& state, const Direction& direction, Random& rng) {
    if (status(state) != "playing") return state;
    auto result = slide(state.board, direction);
    if (!result.changed) return state;
    return {spawn(result.board, rng), state.score + result.score_delta, state.continued};
}

static void show(const Board& board) {
    std::cout << "{\"cells\":[";
    for (int i = 0; i < 16; ++i) {
        if (i) std::cout << ',';
        if (i % 4 == 0) std::cout << '[';
        std::cout << board.at(i);
        if (i % 4 == 3) std::cout << ']';
    }
    std::cout << "]}";
}

static void show(const GameState& state) {
    std::cout << "{\"board\":";
    show(state.board);
    std::cout << ",\"score\":" << state.score << ",\"continued\":" << state.continued
              << ",\"status\":\"" << status(state) << "\"}";
}

static void play() {
    Random rng(std::random_device{}());
    auto state = reset(rng);
    for (;;) {
        show(state);
        std::cout << std::endl;
        std::string key;
        if (!(std::cin >> key) || key == "quit") return;
        if (key == "restart") state = reset(rng);
        else if (key == "continue") {
            if (status(state) == "won") state.continued = true;
        } else state = move(state, {key}, rng);
    }
}

// --case NAME DIRECTION SCORE CONTINUED CELL... (seed N | script [INDEX DRAW]...)
static void example(int argc, char** argv) {
    if (argc < 23) throw std::invalid_argument("Incomplete example");
    std::string name = argv[2];
    Direction direction{argv[3]};
    GameState state{{}, std::stoull(argv[4]), std::stoi(argv[5]) != 0};
    for (int i = 0; i < 16; ++i) state.board.at(i) = std::stoull(argv[6 + i]);
    Random rng(0);
    if (std::string(argv[22]) == "script") {
        rng.script.emplace();
        for (int i = 23; i + 1 < argc; i += 2)
            rng.script->emplace_back(std::stoull(argv[i]), std::stod(argv[i + 1]));
    } else if (argc > 23) rng.engine.seed(std::stoull(argv[23]));
    if (name == "slide") {
        auto result = slide(state.board, direction);
        std::cout << "{\"board\":";
        show(result.board);
        std::cout << ",\"changed\":" << result.changed << ",\"score_delta\":" << result.score_delta << "}";
    } else if (name == "spawn") show(spawn(state.board, rng));
    else if (name == "reset") show(reset(rng));
    else if (name == "move") show(move(state, direction, rng));
    else if (name == "status") std::cout << '"' << status(state) << '"';
    else throw std::invalid_argument("Unknown function");
    if (rng.script && rng.used != rng.script->size()) throw std::logic_error("Unused random draws");
    std::cout << '\n';
}

static int gui(const char* argv0) {
    namespace fs = std::filesystem;
    const auto exe = fs::absolute(argv0);
    for (const auto& dir : {exe.parent_path(), fs::absolute(__FILE__).parent_path(), fs::current_path()}) {
        const auto ui = dir / "2048_ui.py";
        if (!fs::exists(ui)) continue;
#ifdef _WIN32
        auto q_ui = L"\"" + ui.wstring() + L"\"";
        auto q_exe = L"\"" + exe.wstring() + L"\"";
        return int(_wspawnlp(_P_WAIT, L"python", L"python", q_ui.c_str(), q_exe.c_str(), nullptr));
#else
        execlp("python3", "python3", ui.c_str(), exe.c_str(), static_cast<char*>(nullptr));
        throw std::runtime_error("Could not launch Python 3 for Tk");
#endif
    }
    throw std::runtime_error("Place 2048_ui.py alongside this executable");
}

int main(int argc, char** argv) try {
    std::cout << std::boolalpha;
    if (argc == 1) return gui(argv[0]);
    if (std::string(argv[1]) == "--case") example(argc, argv);
    else if (std::string(argv[1]) == "--play") play();
    else throw std::invalid_argument("Use --play or omit arguments to start the GUI");
    return 0;
} catch (const std::exception& err) {
    std::cerr << err.what() << '\n';
    return 2;
}
