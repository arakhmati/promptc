#include "battle.hpp"
#include <iostream>
int main() {
    auto a = battle::compute_influence({{0,1,2},{0,0,0}}, {{0,0,0},{1,2,1}});
    if (a != decltype(a){{{4,1,0},{3,2,1}},{{1,1,0},{2,3,4}}}) return 1;
    auto b = battle::compute_influence({{0,1,0}}, {{1,0,0},{1,2,0}});
    if (b != decltype(b){{{0,0,0}},{{6,3,6}}}) return 1;
    auto frame = battle::advance({}, {3,24,16}, 1);
    if (frame.size() != 922 || frame[0] != 1) return 1;
    for (int i=10; i<16; i+=2) if (frame[i] != 24 || frame[i+1] != 16) return 1;
    std::cout << "ok\n";
}
