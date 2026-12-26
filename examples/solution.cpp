// Contoh solusi: jumlahkan semua apel di N kotak. Cocok dengan format input contoh di Studio.
#include <iostream>
using namespace std;

int main() {
    int n;
    cin >> n;
    long long total = 0;
    for (int i = 0; i < n; i++) {
        long long a;
        cin >> a;
        total += a;
    }
    cout << total << endl;
    return 0;
}
