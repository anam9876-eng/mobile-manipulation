#!/usr/bin/env python3
import rospy
import cv2
import numpy as np
import pyrealsense2 as rs
import mediapipe as mp
from geometry_msgs.msg import Point
from std_msgs.msg import Bool, Int8
import math

# ──────────────────────────────────────────
# 유틸
# ──────────────────────────────────────────
def norm(v):
    return v / (np.linalg.norm(v) + 1e-8)

def to_palm_global(pt_glob, R_palm, T_inv):
    # 마커 기준 좌표 pt_glob → Palm 로컬 좌표
    return (R_palm.T @ pt_glob).ravel()

def finger_angle(p_mcp, p_pip, p_tip):
    v1, v2 = p_pip - p_mcp, p_tip - p_pip
    cos_t = np.dot(v1, v2) / (np.linalg.norm(v1)*np.linalg.norm(v2) + 1e-6)
    return np.degrees(np.arccos(np.clip(cos_t, -1, 1)))

def thumb_flex_cmc(p_cmc, p_mcp, p_tip):
    v0 = p_mcp - p_cmc
    v1 = p_tip - p_mcp
    cos_t = np.dot(v0, v1) / (np.linalg.norm(v0)*np.linalg.norm(v1) + 1e-6)
    return np.degrees(np.arccos(np.clip(cos_t, -1, 1)))

OPEN_US, CLOSE_US = 1650, 1100
OPEN_PWM, CLOSE_PWM = OPEN_US, CLOSE_US

def angle_to_openclose(angle, thr=95):
    return OPEN_PWM if angle < thr else CLOSE_PWM

# ──────────────────────────────────────────
# 상수
# ──────────────────────────────────────────
WRIST = 0
TIPS  = [4, 8, 12, 16, 20]
MCP   = [2, 5, 9, 13, 17]
PIP   = [3, 6,10, 14, 18]

TH_OPEN, TH_CLOSE = 10, 5
THUMB_POS_OPEN, THUMB_POS_CLOSE = 1650, 1100

# ───────────── LOCK 상태 콜백 ──────────────
lock_pressed = False
def lock_cb(msg: Bool):
    global lock_pressed
    lock_pressed = msg.data

# ──────────────────────────────────────────
# 깊이 → 3D (카메라 좌표) 헬퍼
# ──────────────────────────────────────────
def get_landmark_3d(lm_idx, hand_lm, depth_frame, intr, win=2):
    u = int(hand_lm[lm_idx].x * intr.width)
    v = int(hand_lm[lm_idx].y * intr.height)
    vals = []
    for dx in range(-win, win + 1):
        for dy in range(-win, win + 1):
            x, y = u + dx, v + dy
            if 0 <= x < intr.width and 0 <= y < intr.height:
                d = depth_frame.get_distance(x, y)
                if d > 0.1:
                    vals.append(d)
    if not vals:
        return None
    depth = np.mean(vals)
    return np.array(rs.rs2_deproject_pixel_to_point(intr, [u, v], depth))

# ──────────────────────────────────────────
def main():
    rospy.init_node("hand_controlled_robot_arm")
    pub_pos     = rospy.Publisher("/robot_arm/target_position", Point, queue_size=10)
    pub_gripper = rospy.Publisher("/gripper_cmd", Int8, queue_size=10)
    rospy.Subscriber("/lock_switch", Bool, lock_cb)

    # 카메라 매트릭스(ArUco용)
    camera_matrix = np.array([[358.9792, 0.0,     338.2827],
                              [0.0,      481.1011, 216.7561],
                              [0.0,      0.0,       1.0]])
    dist_coeffs = np.array([0.024017, 0.096752, -0.023020, 0.011180, 0.0])

    # Kalman
    kf = cv2.KalmanFilter(6, 3)
    kf.measurementMatrix = np.zeros((3, 6), dtype=np.float32)
    kf.measurementMatrix[0, 0] = 1
    kf.measurementMatrix[1, 1] = 1
    kf.measurementMatrix[2, 2] = 1
    kf.transitionMatrix = np.array([
        [1,0,0,1,0,0],
        [0,1,0,0,1,0],
        [0,0,1,0,0,1],
        [0,0,0,1,0,0],
        [0,0,0,0,1,0],
        [0,0,0,0,0,1]
    ], dtype=np.float32)
    kf.processNoiseCov     = np.eye(6, dtype=np.float32) * 1e-4
    kf.measurementNoiseCov = np.eye(3, dtype=np.float32) * 1e-2
    kalman_initialized = False

    # ArUco
    aruco_dict  = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    parameters  = cv2.aruco.DetectorParameters()
    marker_len  = 0.1

    # MediaPipe
    mp_hands = mp.solutions.hands
    hands = mp_hands.Hands(
        max_num_hands=2,
        model_complexity=1,
        min_detection_confidence=0.5,
        min_tracking_confidence=0.5
    )
    mp_drawing = mp.solutions.drawing_utils

    # RealSense
    pipeline = rs.pipeline()
    config   = rs.config()
    config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
    config.enable_stream(rs.stream.depth, 640, 480, rs.format.z16, 30)
    profile  = pipeline.start(config)
    align    = rs.align(rs.stream.color)
    FLIPPED_VIEW = True   # 카메라가 좌우반전돼 보이면 True

    # intrinsics 캐싱
    intr_depth = profile.get_stream(rs.stream.depth)\
                        .as_video_stream_profile().get_intrinsics()
    intr_color = profile.get_stream(rs.stream.color)\
                        .as_video_stream_profile().get_intrinsics()

    # 좌표계
    R_inv = None
    T_inv = None
    rvec_fixed = None
    tvec_fixed = None

    # 상태 변수
    prev_msg   = None
    prev_state = -1
    threshold  = 0.01
    tracked_wrist_uv   = None
    RIGHT_SCORE_THR    = 0.6

    try:
        while not rospy.is_shutdown():
            frames        = pipeline.wait_for_frames()
            aligned_frames= align.process(frames)
            color_frame   = aligned_frames.get_color_frame()
            depth_frame   = aligned_frames.get_depth_frame()
            if not color_frame or not depth_frame:
                continue

            color_image = np.asanyarray(color_frame.get_data())
            gray        = cv2.cvtColor(color_image, cv2.COLOR_BGR2GRAY)

            # ── ArUco pose
            corners, ids, _ = cv2.aruco.detectMarkers(gray, aruco_dict, parameters=parameters)
            if ids is not None and 1 in ids:
                idx = np.where(ids == 1)[0][0]
                rvec, tvec, _ = cv2.aruco.estimatePoseSingleMarkers(
                    [corners[idx]], marker_len, camera_matrix, dist_coeffs
                )
                rvec_fixed = rvec[0]
                tvec_fixed = tvec[0]
                cv2.drawFrameAxes(color_image, camera_matrix, dist_coeffs, rvec_fixed, tvec_fixed, 0.05)

                if R_inv is None and T_inv is None:
                    R, _  = cv2.Rodrigues(rvec_fixed)
                    T     = tvec_fixed.reshape((3,1))
                    R_inv = R.T
                    T_inv = -R_inv @ T
                    print("✅ 마커 1번 기준 좌표계 고정 완료")

            rgb_image = cv2.cvtColor(color_image, cv2.COLOR_BGR2RGB)
            results   = hands.process(rgb_image)

            def wrist_uv_from_lm(lm):
                u = int(lm.landmark[0].x * 640)
                v = int(lm.landmark[0].y * 480)
                return np.array([u, v], dtype=np.float32)

            selected_lm = None

            # ── 오른손만 유지
            if results.multi_hand_landmarks and results.multi_handedness and R_inv is not None:
                rights = []
                for lm, hd in zip(results.multi_hand_landmarks, results.multi_handedness):
                    label = hd.classification[0].label  # 'Left'/'Right'
                    score = hd.classification[0].score
                    want_right = ('Left' if FLIPPED_VIEW else 'Right')
                    if label == want_right and score >= RIGHT_SCORE_THR:
                        rights.append((lm, score))

                if len(rights) > 0:
                    if tracked_wrist_uv is None:
                        selected_lm = rights[0][0]
                        tracked_wrist_uv = wrist_uv_from_lm(selected_lm)
                    else:
                        min_dist = 1e9
                        best_uv  = tracked_wrist_uv.copy()
                        for lm, _ in rights:
                            uv = wrist_uv_from_lm(lm)
                            dist = np.linalg.norm(uv - tracked_wrist_uv)
                            if dist < min_dist:
                                min_dist   = dist
                                selected_lm= lm
                                best_uv    = uv
                        tracked_wrist_uv = best_uv

            # 오른손을 못 잡았다면 프레임 스킵
            if selected_lm is None:
                cv2.imshow("Hand Tracker", color_image)
                key = cv2.waitKey(1) & 0xFF
                if key == 27:  # ESC
                    break
                elif key == ord('r'):
                    tracked_wrist_uv = None
                continue

            # ── 선택된 오른손으로만 후속 처리
            mp_drawing.draw_landmarks(color_image, selected_lm, mp_hands.HAND_CONNECTIONS)
            hlm = selected_lm.landmark

            wrist = hlm[WRIST]
            u = int(wrist.x * 640)
            v = int(wrist.y * 480)
            cv2.circle(color_image, (u, v), 5, (0,255,255), -1)

            # 깊이 샘플링
            depth_vals = []
            for dx in range(-2, 3):
                for dy in range(-2, 3):
                    x, y = u + dx, v + dy
                    if 0 <= x < intr_depth.width and 0 <= y < intr_depth.height:
                        d = depth_frame.get_distance(x, y)
                        if d > 0.1:
                            depth_vals.append(d)
            if not depth_vals:
                cv2.imshow("Hand Tracker", color_image)
                key = cv2.waitKey(1) & 0xFF
                if key == 27: break
                elif key == ord('r'): tracked_wrist_uv = None
                continue

            depth    = np.mean(depth_vals)
            point_3d = rs.rs2_deproject_pixel_to_point(intr_color, [u, v], depth)
            X_cam    = np.array(point_3d).reshape((3,1))

            # 디버그 텍스트
            cv2.putText(color_image, f"(u,v): ({u},{v})",            (u+10, v-30), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
            cv2.putText(color_image, f"depth: {depth:.3f} m",        (u+10, v-15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
            cv2.putText(color_image, f"3D: ({point_3d[0]:.2f}, {point_3d[1]:.2f}, {point_3d[2]:.2f}) m",
                        (u+10, v+5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)

            # 마커 좌표계로 변환 + 칼만
            X_rel = R_inv @ X_cam + T_inv
            meas  = X_rel.astype(np.float32)
            if not kalman_initialized:
                kf.statePre[:3, 0] = meas.ravel()
                kf.statePre[3:, 0] = 0
                kalman_initialized = True
            kf.predict()
            kf.correct(meas)
            X_filtered = kf.statePost[:3]

            # ROS position publish
            msg = Point()
            msg.x = np.clip(X_filtered[1, 0], 0.0, 0.5)
            msg.y = -(np.clip(X_filtered[0, 0], -0.4, 0.4))
            msg.z = np.clip(0.95 - point_3d[2], 0.0, 0.55)
            text4 = f"MARKER 3D: ({msg.x :.2f}, {msg.y :.2f}, {msg.z:.2f}) m"
            cv2.putText(color_image, text4, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (0,255,255), 1)
            
            if prev_msg is None or \
               abs(msg.x - prev_msg.x) > threshold or \
               abs(msg.y - prev_msg.y) > threshold or \
               abs(msg.z - prev_msg.z) > threshold:
                if lock_pressed:
                    pub_pos.publish(msg)
                    prev_msg = msg

            # ── Palm 프레임 계산
            pts_idx = [0,5,9,17]
            p_glob  = []
            miss    = False
            for i in pts_idx:
                p = get_landmark_3d(i, hlm, depth_frame, intr_depth)
                if p is None:
                    miss = True
                    break
                p_glob.append((R_inv @ p.reshape(3,1) + T_inv).ravel())
            if miss:
                cv2.imshow("Hand Tracker", color_image)
                key = cv2.waitKey(1) & 0xFF
                if key == 27: break
                elif key == ord('r'): tracked_wrist_uv = None
                continue

            p_w, p_idx, p_mid, p_pky = p_glob
            v_x = norm(p_mid - p_w)
            v_z = norm(np.cross(p_idx - p_pky, v_x))
            v_y = np.cross(v_z, v_x)
            R_palm = np.stack([v_x, v_y, v_z], axis=1)
            to_palm = lambda p: (R_palm.T @ p).ravel()

            # ── 손가락 각도
            ang_list = []
            miss = False
            for ti, mi, pi in zip(TIPS, MCP, PIP):
                p_mcp_g = get_landmark_3d(mi, hlm, depth_frame, intr_depth)
                p_pip_g = get_landmark_3d(pi, hlm, depth_frame, intr_depth)
                p_tip_g = get_landmark_3d(ti, hlm, depth_frame, intr_depth)
                if any(x is None for x in (p_mcp_g, p_pip_g, p_tip_g)):
                    miss = True
                    break
                p_mcp_g = (R_inv @ p_mcp_g.reshape(3,1) + T_inv).ravel()
                p_pip_g = (R_inv @ p_pip_g.reshape(3,1) + T_inv).ravel()
                p_tip_g = (R_inv @ p_tip_g.reshape(3,1) + T_inv).ravel()

                p_mcp = to_palm_global(p_mcp_g, R_palm, T_inv)
                p_pip = to_palm_global(p_pip_g, R_palm, T_inv)
                p_tip = to_palm_global(p_tip_g, R_palm, T_inv)
                ang_list.append(finger_angle(p_mcp, p_pip, p_tip))

            if miss:
                cv2.imshow("Hand Tracker", color_image)
                key = cv2.waitKey(1) & 0xFF
                if key == 27: break
                elif key == ord('r'): tracked_wrist_uv = None
                continue

            # ── Thumb CMC 굽힘각
            p_cmc_g = get_landmark_3d(1, hlm, depth_frame, intr_depth)
            p_mcp_g = get_landmark_3d(2, hlm, depth_frame, intr_depth)
            p_tip_g = get_landmark_3d(4, hlm, depth_frame, intr_depth)
            if any(x is None for x in (p_cmc_g, p_mcp_g, p_tip_g)):
                cv2.imshow("Hand Tracker", color_image)
                key = cv2.waitKey(1) & 0xFF
                if key == 27: break
                elif key == ord('r'): tracked_wrist_uv = None
                continue

            p_cmc_g = (R_inv @ p_cmc_g.reshape(3,1) + T_inv).ravel()
            p_mcp_g = (R_inv @ p_mcp_g.reshape(3,1) + T_inv).ravel()
            p_tip_g = (R_inv @ p_tip_g.reshape(3,1) + T_inv).ravel()

            p_cmc = to_palm_global(p_cmc_g, R_palm, T_inv)
            p_mcp = to_palm_global(p_mcp_g, R_palm, T_inv)
            p_tip = to_palm_global(p_tip_g, R_palm, T_inv)
            thumb_deg = thumb_flex_cmc(p_cmc, p_mcp, p_tip)

            # ── 로그
            finger_names = ["Thumb", "Index", "Middle", "Ring", "Pinky"]
            for idx, deg in enumerate(ang_list):
                print(f"{finger_names[idx]:>6}: {deg:5.1f}°", end="  ")
            print()

            # ── 엄지 벌림/닫힘 상태머신
            p_tip_loc = to_palm((R_inv @ get_landmark_3d(4, hlm, depth_frame, intr_depth).reshape(3,1) + T_inv).ravel())
            p_cmc_loc = to_palm((R_inv @ get_landmark_3d(1, hlm, depth_frame, intr_depth).reshape(3,1) + T_inv).ravel())
            phi = math.degrees(math.atan2(p_tip_loc[1] - p_cmc_loc[1], p_tip_loc[0] - p_cmc_loc[0]))

            if not hasattr(main, "thumb_state"):
                main.thumb_state = "CLOSE"
            if   abs(phi) > TH_OPEN:  main.thumb_state = "OPEN"
            elif abs(phi) < TH_CLOSE: main.thumb_state = "CLOSE"

            us_pos = THUMB_POS_OPEN if main.thumb_state == "OPEN" else THUMB_POS_CLOSE

            pulses_raw = [
                us_pos,                             # Servo 0 : 엄지 벌림
                angle_to_openclose(ang_list[1]),    # Servo 1 : 엄지 굽힘(임시로 index 각 사용 중)
                angle_to_openclose(ang_list[1]),    # Servo 2 : 검지
                angle_to_openclose(ang_list[1]),    # Servo 3 : 중지
                angle_to_openclose(ang_list[1]),    # Servo 4 : 약지
                angle_to_openclose(ang_list[1])     # Servo 5 : 새끼
            ]

            state = 1 if angle_to_openclose(ang_list[1]) == 1650 else 0
            if lock_pressed and state != prev_state:
                pub_gripper.publish(Int8(state))
                prev_state = state

            # ── draw origin (optional)
            if rvec_fixed is not None and tvec_fixed is not None:
                origin_pt = np.array([[0.0, 0.0, 0.0]], dtype=np.float32)
                wrist_pt  = X_filtered.T.astype(np.float32)
                img_origin, _ = cv2.projectPoints(origin_pt, rvec_fixed, tvec_fixed, camera_matrix, dist_coeffs)
                p0 = tuple(img_origin[0].ravel().astype(int))
                #cv2.circle(color_image, p0, 6, (0,255,0), -1)
                #cv2.putText(color_image, "origin", (p0[0]+5, p0[1]-5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,255,0), 1)

            cv2.imshow("Hand Tracker", color_image)
            key = cv2.waitKey(1) & 0xFF
            if key == 27:
                break
            elif key == ord('r'):
                tracked_wrist_uv = None
                continue

    finally:
        pipeline.stop()
        cv2.destroyAllWindows()

if __name__ == "__main__":
    main()
