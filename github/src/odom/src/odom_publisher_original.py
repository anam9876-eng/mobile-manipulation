#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import rospy
import tf2_ros
import tf_conversions
from std_msgs.msg import Int32
from nav_msgs.msg import Odometry
from geometry_msgs.msg import Quaternion, TransformStamped
import math

class OdometryPublisher:
    def __init__(self):
        # 1) 노드 초기화 (이름은 필요에 따라 변경 가능)
        rospy.init_node('odom_publisher', anonymous=False)

        # 2) 파라미터 로드 (launch 파일이나 rosparam 으로 조정 가능)
        self.wheel_radius = rospy.get_param('~wheel_radius', 0.10)   # (m)
        self.encoder_cpr  = rospy.get_param('~encoder_cpr', 3588)    # counts/rev
        self.wheel_base   = rospy.get_param('~wheel_base', 0.46)     # (m)

        # 3) 내부 상태 초기화
        self.prev_cnt_l = None
        self.prev_cnt_r = None
        self.prev_time  = None
        self.x  = 0.0   # 좌표 (odom 기준)
        self.y  = 0.0
        self.th = 0.0   # yaw

        # 4) 엔코더 토픽 구독자 설정
        rospy.Subscriber('/encoder_left',  Int32, self.encoder_left_callback,  queue_size=1)
        rospy.Subscriber('/encoder_right', Int32, self.encoder_right_callback, queue_size=1)

        # 5) Odometry 퍼블리셔 및 TF 브로드캐스터 생성
        self.odom_pub = rospy.Publisher('/odom', Odometry, queue_size=10)
        self.tf_broadcaster = tf2_ros.TransformBroadcaster()

        # 6) 엔코더 값 저장용 변수
        self.cnt_l = None
        self.cnt_r = None

        # 7) 주기적 계산을 위한 Timer (주기: update_rate)
        update_hz = rospy.get_param('~update_rate', 20.0)  # 기본 20Hz
        rospy.Timer(rospy.Duration(1.0 / update_hz), self.timer_callback)

        rospy.loginfo("[odom_publisher] Ready and waiting for encoder data...")

    def encoder_left_callback(self, msg):
        self.cnt_l = msg.data

    def encoder_right_callback(self, msg):
        self.cnt_r = msg.data

    def timer_callback(self, event):
        # 1) 엔코더 값이 준비되지 않았으면 리턴
        if self.cnt_l is None or self.cnt_r is None:
            return

        # 2) 이전 카운트가 None이면 초기값 설정 후 리턴
        if self.prev_cnt_l is None or self.prev_cnt_r is None:
            self.prev_cnt_l = self.cnt_l
            self.prev_cnt_r = self.cnt_r
            self.prev_time  = event.current_real
            return

        # 3) 시간 간격 dt 계산
        current_time = event.current_real
        dt = (current_time - self.prev_time).to_sec()
        if dt <= 0.0:
            return

        # 4) 카운트 변화량 계산 (롤오버 처리 생략, 필요 시 추가)
        delta_cnt_l = self.cnt_l - self.prev_cnt_l
        delta_cnt_r = self.cnt_r - self.prev_cnt_r

        # 5) 바퀴별 이동 거리 계산
        ticks_per_rev = float(self.encoder_cpr)
        wheel_circumf = 2.0 * math.pi * self.wheel_radius

        dist_l = (delta_cnt_l / ticks_per_rev) * wheel_circumf
        dist_r = (delta_cnt_r / ticks_per_rev) * wheel_circumf

        # 6) 로봇 중심 기준 선형 이동량 및 회전량 계산
        dist_center = (dist_r + dist_l) / 2.0
        delta_th    = (dist_r - dist_l) / self.wheel_base

        # 7) 누적 포즈(x, y, th) 업데이트
        dx = dist_center * math.cos(self.th + delta_th / 2.0)
        dy = dist_center * math.sin(self.th + delta_th / 2.0)
        self.x  += dx
        self.y  += dy
        self.th += delta_th

        # 8) 선형 속도(v) 및 각속도(ω) 계산
        vx  = dist_center / dt
        vth = delta_th    / dt

        # 9) Odometry 메시지 작성
        odom_msg = Odometry()
        odom_msg.header.stamp    = current_time
        odom_msg.header.frame_id = "odom"
        odom_msg.child_frame_id  = "base_link"

        # 위치(pose) 정보
        odom_msg.pose.pose.position.x = self.x
        odom_msg.pose.pose.position.y = self.y
        odom_msg.pose.pose.position.z = 0.0
        quat = tf_conversions.transformations.quaternion_from_euler(0, 0, self.th)
        odom_msg.pose.pose.orientation = Quaternion(*quat)

        # 공분산 설정 (모두 0.0으로 되어 있음)
        for i in range(36):
            odom_msg.pose.covariance[i] = 0.0
            odom_msg.twist.covariance[i] = 0.0

        # 속도(twist) 정보 (base_link 기준)
        odom_msg.twist.twist.linear.x  = vx
        odom_msg.twist.twist.linear.y  = 0.0
        odom_msg.twist.twist.angular.z = vth

        # 10) TF(odom → base_link) 브로드캐스트
        t = TransformStamped()
        t.header.stamp    = current_time
        t.header.frame_id = "odom"
        t.child_frame_id  = "base_link"
        t.transform.translation.x = self.x
        t.transform.translation.y = self.y
        t.transform.translation.z = 0.0
        t.transform.rotation.x = quat[0]
        t.transform.rotation.y = quat[1]
        t.transform.rotation.z = quat[2]
        t.transform.rotation.w = quat[3]
        self.tf_broadcaster.sendTransform(t)

        # 11) Odometry 토픽 퍼블리시
        self.odom_pub.publish(odom_msg)

        # 12) 상태 변수 갱신
        self.prev_cnt_l = self.cnt_l
        self.prev_cnt_r = self.cnt_r
        self.prev_time  = current_time

    def run(self):
        rospy.spin()

if __name__ == '__main__':
    try:
        node = OdometryPublisher()
        node.run()
    except rospy.ROSInterruptException:
        pass