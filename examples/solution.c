#include <stdio.h>

int main(void) {
    int n;
    scanf("%d", &n);
    long long total = 0;
    for (int i = 0; i < n; i++) {
        long long a;
        scanf("%lld", &a);
        total += a;
    }
    printf("%lld\n", total);
    return 0;
}
