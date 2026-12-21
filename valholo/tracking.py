"""Spatial intelligence: IMU complementary-filter pose, prediction,
world->hologram anchoring, Lucas-Kanade feature tracking.

OpenVINS / ORB-SLAM3 are the designated on-device VIO engines; they are
external native dependencies integrated behind PoseSource (see
documentation/ARCHITECTURE.md) — this module provides the always-available
IMU+LK fallback and the coordinate machinery both paths share. It does not
claim VIO-grade accuracy.
"""
from __future__ import annotations
import numpy as np


def quat_mul(a, b):
    w1, x1, y1, z1 = a; w2, x2, y2, z2 = b
    return np.array([w1*w2-x1*x2-y1*y2-z1*z2, w1*x2+x1*w2+y1*z2-z1*y2,
                     w1*y2-x1*z2+y1*w2+z1*x2, w1*z2+x1*y2-y1*x2+z1*w2])


def quat_to_matrix(q):
    w, x, y, z = q / np.linalg.norm(q)
    return np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


class PoseTracker:
    """Gyro integration + accelerometer gravity correction (complementary)."""

    def __init__(self, alpha=0.98):
        self.q = np.array([1.0, 0, 0, 0])
        self.pos = np.zeros(3)
        self.vel = np.zeros(3)
        self.alpha = alpha
        self.confidence = 0.0
        self._last_t = None

    def update(self, imu):
        t, gyro, accel = imu["t"], np.asarray(imu["gyro_rad_s"]), np.asarray(imu["accel_m_s2"])
        if self._last_t is None:
            self._last_t = t
            return self.pose()
        dt = min(max(t - self._last_t, 0.0), 0.1)
        self._last_t = t
        if dt == 0:
            return self.pose()
        # gyro integration
        angle = np.linalg.norm(gyro) * dt
        if angle > 1e-9:
            axis = gyro / np.linalg.norm(gyro)
            dq = np.concatenate([[np.cos(angle/2)], axis * np.sin(angle/2)])
            self.q = quat_mul(self.q, dq)
            self.q /= np.linalg.norm(self.q)
        # gravity correction: rotate measured accel toward world -Z estimate
        a_norm = np.linalg.norm(accel)
        if 8.0 < a_norm < 11.5:  # near-static: accel ~ gravity
            g_body = accel / a_norm
            g_world_est = quat_to_matrix(self.q) @ g_body
            # small corrective rotation toward [0,0,1]
            err = np.cross(g_world_est, np.array([0, 0, 1.0]))
            corr_angle = (1 - self.alpha) * np.linalg.norm(err)
            if corr_angle > 1e-9:
                axis_w = err / (np.linalg.norm(err) + 1e-12)
                # express correction in body frame
                axis_b = quat_to_matrix(self.q).T @ axis_w
                dq = np.concatenate([[np.cos(corr_angle/2)],
                                     axis_b * np.sin(corr_angle/2)])
                self.q = quat_mul(self.q, dq)
                self.q /= np.linalg.norm(self.q)
            self.confidence = min(1.0, self.confidence + 0.05)
        else:
            self.confidence = max(0.0, self.confidence - 0.02)
        # crude translation (double integration drifts; VIO replaces this)
        a_world = quat_to_matrix(self.q) @ accel - np.array([0, 0, 9.81])
        self.vel += a_world * dt
        self.vel *= 0.98  # leak: bounds drift in fallback mode
        self.pos += self.vel * dt
        return self.pose()

    def pose(self):
        return {"position_m": self.pos.copy(), "quaternion_wxyz": self.q.copy(),
                "rotation": quat_to_matrix(self.q), "velocity_m_s": self.vel.copy(),
                "confidence": self.confidence,
                "source": "imu-complementary-fallback"}

    def predict(self, horizon_s, angular_vel):
        q = self.q.copy()
        angle = np.linalg.norm(angular_vel) * horizon_s
        if angle > 1e-9:
            axis = np.asarray(angular_vel) / np.linalg.norm(angular_vel)
            q = quat_mul(q, np.concatenate([[np.cos(angle/2)],
                                            axis * np.sin(angle/2)]))
        return {"position_m": self.pos + self.vel * horizon_s,
                "quaternion_wxyz": q / np.linalg.norm(q)}


class AnchorManager:
    """World / surface / object anchors -> hologram reconstruction coords.
    The optical output frame differs from the camera frame by the calibrated
    extrinsic T_optical_camera; ignoring it is the classic registration bug."""

    def __init__(self, t_optical_camera=None):
        self.T_oc = np.eye(4) if t_optical_camera is None else np.asarray(t_optical_camera, float)
        self.anchors = {}

    def add(self, name, position_world, kind="world"):
        self.anchors[name] = {"position": np.asarray(position_world, float), "kind": kind}

    def to_hologram(self, name, pose):
        """Anchor position in optical-output coordinates given camera pose."""
        p_w = self.anchors[name]["position"]
        R_wc, t_wc = pose["rotation"], pose["position_m"]
        p_cam = R_wc.T @ (p_w - t_wc)
        p_opt = self.T_oc[:3, :3] @ p_cam + self.T_oc[:3, 3]
        depth = max(p_opt[2], 1e-3)
        return {"position_optical_m": p_opt, "depth_m": float(depth),
                "bearing_rad": [float(np.arctan2(p_opt[0], depth)),
                                float(np.arctan2(p_opt[1], depth))]}


def lucas_kanade(prev, curr, points, window=7, iterations=10):
    """Pyramidal-free LK optical flow for a set of (x,y) points.
    Returns (new_points, ok_mask). Sufficient for the fallback tracker and
    simulation; OpenVINS KLT is the on-device path."""
    prev = np.asarray(prev, float); curr = np.asarray(curr, float)
    gy, gx = np.gradient(curr)
    half = window // 2
    out, ok = [], []
    ny, nx = curr.shape
    for (x, y) in points:
        dx = dy = 0.0
        good = True
        for _ in range(iterations):
            xi, yi = int(round(x + dx)), int(round(y + dy))
            if not (half <= xi < nx - half and half <= yi < ny - half):
                good = False; break
            patch_c = curr[yi-half:yi+half+1, xi-half:xi+half+1]
            patch_p = prev[int(round(y))-half:int(round(y))+half+1,
                           int(round(x))-half:int(round(x))+half+1]
            if patch_p.shape != patch_c.shape:
                good = False; break
            it = (patch_c - patch_p).ravel()
            ix = gx[yi-half:yi+half+1, xi-half:xi+half+1].ravel()
            iy = gy[yi-half:yi+half+1, xi-half:xi+half+1].ravel()
            A = np.stack([ix, iy], axis=1)
            ata = A.T @ A
            if np.linalg.det(ata) < 1e-6:
                good = False; break
            step = -np.linalg.solve(ata, A.T @ it)
            dx += step[0]; dy += step[1]
            if np.linalg.norm(step) < 0.01:
                break
        out.append((x + dx, y + dy)); ok.append(good)
    return np.array(out), np.array(ok)
