// VALHOLO native core (C++20): lock-free SPSC ring, 2D FFT, angular-spectrum
// propagation, Gerchberg-Saxton. Hardware-independent; Android/ARM64 and
// desktop build from the same source. NEON/Vulkan paths plug in behind
// these interfaces (gpu/compute_shaders) — they are not claimed until
// measured on device.
#pragma once
#include <atomic>
#include <cmath>
#include <complex>
#include <cstddef>
#include <vector>

namespace valholo {

// Bounded lock-free single-producer/single-consumer ring. Drop-oldest is
// NOT safe lock-free; instead publish() returns false when full and the
// caller counts the drop — bounded latency, predictable memory.
template <typename T, std::size_t Capacity>
class SpscRing {
 public:
  bool publish(const T& value) {
    const auto head = head_.load(std::memory_order_relaxed);
    const auto next = (head + 1) % Capacity;
    if (next == tail_.load(std::memory_order_acquire)) return false;
    buffer_[head] = value;
    head_.store(next, std::memory_order_release);
    return true;
  }
  bool consume(T& out) {
    const auto tail = tail_.load(std::memory_order_relaxed);
    if (tail == head_.load(std::memory_order_acquire)) return false;
    out = buffer_[tail];
    tail_.store((tail + 1) % Capacity, std::memory_order_release);
    return true;
  }

 private:
  std::vector<T> buffer_ = std::vector<T>(Capacity);
  std::atomic<std::size_t> head_{0}, tail_{0};
};

inline void fft1d(std::vector<std::complex<double>>& a, bool inverse) {
  const std::size_t n = a.size();
  for (std::size_t i = 1, j = 0; i < n; ++i) {
    std::size_t bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) std::swap(a[i], a[j]);
  }
  for (std::size_t len = 2; len <= n; len <<= 1) {
    const double ang = (inverse ? 2 : -2) * M_PI / static_cast<double>(len);
    for (std::size_t i = 0; i < n; i += len)
      for (std::size_t k = 0; k < len / 2; ++k) {
        const auto w = std::polar(1.0, ang * static_cast<double>(k));
        const auto u = a[i + k], v = a[i + k + len / 2] * w;
        a[i + k] = u + v;
        a[i + k + len / 2] = u - v;
      }
  }
  if (inverse)
    for (auto& v : a) v /= static_cast<double>(n);
}

inline void fft2d(std::vector<std::complex<double>>& a, int n, bool inverse) {
  std::vector<std::complex<double>> line(n);
  for (int y = 0; y < n; ++y) {
    for (int x = 0; x < n; ++x) line[x] = a[y * n + x];
    fft1d(line, inverse);
    for (int x = 0; x < n; ++x) a[y * n + x] = line[x];
  }
  for (int x = 0; x < n; ++x) {
    for (int y = 0; y < n; ++y) line[y] = a[y * n + x];
    fft1d(line, inverse);
    for (int y = 0; y < n; ++y) a[y * n + x] = line[y];
  }
}

// Band-limited angular spectrum propagation, square n x n, pitch/wavelength/z in metres.
inline std::vector<std::complex<double>> propagateAsm(
    std::vector<std::complex<double>> field, int n, double pitch,
    double wavelength, double z) {
  fft2d(field, n, false);
  const double invL2 = 1.0 / (wavelength * wavelength);
  for (int y = 0; y < n; ++y)
    for (int x = 0; x < n; ++x) {
      const double fx = (x < n / 2 ? x : x - n) / (n * pitch);
      const double fy = (y < n / 2 ? y : y - n) / (n * pitch);
      const double f2 = fx * fx + fy * fy;
      auto& v = field[y * n + x];
      v = (f2 < invL2)
              ? v * std::polar(1.0, 2 * M_PI * z * std::sqrt(invL2 - f2))
              : std::complex<double>(0, 0);
    }
  fft2d(field, n, true);
  return field;
}

// Phase-only Gerchberg-Saxton. Returns phase in [-pi, pi].
inline std::vector<double> gerchbergSaxton(const std::vector<double>& target,
                                           int n, double pitch,
                                           double wavelength, double z,
                                           int iterations) {
  std::vector<double> phase(n * n);
  unsigned seed = 12345;  // deterministic LCG init: reproducible benchmarks
  for (auto& p : phase) {
    seed = seed * 1664525u + 1013904223u;
    p = (seed / 4294967296.0) * 2 * M_PI - M_PI;
  }
  for (int it = 0; it < iterations; ++it) {
    std::vector<std::complex<double>> slm(n * n);
    for (int i = 0; i < n * n; ++i) slm[i] = std::polar(1.0, phase[i]);
    auto image = propagateAsm(slm, n, pitch, wavelength, z);
    std::vector<std::complex<double>> constrained(n * n);
    for (int i = 0; i < n * n; ++i)
      constrained[i] = std::polar(target[i], std::arg(image[i]));
    auto back = propagateAsm(constrained, n, pitch, wavelength, -z);
    for (int i = 0; i < n * n; ++i) phase[i] = std::arg(back[i]);
  }
  return phase;
}

}  // namespace valholo
