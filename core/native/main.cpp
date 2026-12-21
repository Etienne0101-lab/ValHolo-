// valholo-native: diagnose + hologram self-check (simulation, labelled).
#include <chrono>
#include <cmath>
#include <iostream>
#include "valholo_core.hpp"

int main(int argc, char** argv) {
  const int n = (argc > 1) ? std::stoi(argv[1]) : 128;
  std::vector<double> target(n * n, 0.0);
  for (int y = 0; y < n; ++y)
    for (int x = 0; x < n; ++x) {
      const double r = std::hypot(x - n / 2.0, y - n / 2.0);
      target[y * n + x] = std::exp(-std::pow(r - n * 0.28, 2) / 18.0);
    }
  const auto t0 = std::chrono::steady_clock::now();
  auto phase = valholo::gerchbergSaxton(target, n, 8e-6, 532e-9, 0.15, 30);
  std::vector<std::complex<double>> slm(n * n);
  for (int i = 0; i < n * n; ++i) slm[i] = std::polar(1.0, phase[i]);
  auto recon = valholo::propagateAsm(slm, n, 8e-6, 532e-9, 0.15);
  double ma = 0, mb = 0;
  std::vector<double> amp(n * n);
  for (int i = 0; i < n * n; ++i) { amp[i] = std::abs(recon[i]); ma += amp[i]; mb += target[i]; }
  ma /= n * n; mb /= n * n;
  double num = 0, da = 0, db = 0;
  for (int i = 0; i < n * n; ++i) {
    num += (amp[i] - ma) * (target[i] - mb);
    da += std::pow(amp[i] - ma, 2); db += std::pow(target[i] - mb, 2);
  }
  const double ms = std::chrono::duration<double, std::milli>(
                        std::chrono::steady_clock::now() - t0).count();
  std::cout << "VALHOLO native core — SIMULATED reconstruction\n"
            << "size=" << n << " correlation=" << num / std::sqrt(da * db)
            << " measured_ms=" << ms << "\n";
  return (num / std::sqrt(da * db) > 0.8) ? 0 : 1;
}
