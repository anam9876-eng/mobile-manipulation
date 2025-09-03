#!/usr/bin/env python3
import rospy
import tf2_ros
import tf_conversions
from std_msgs.msg import Int32
from nav_msgs.msg import Odometry
from geometry_msgs.msg import Quaternion, TransformStamped
from sensor_msgs.msg import Imu
import math

class FusedOdometryPublisher:
    def __init__(self):
        rospy.init_node('fused_odom_publisher', anonymous=False)

        self.wheel_radius = rospy.get_param('~wheel_radius', 0.10)
        self.encoder_cpr  = rospy.get_param('~encoder_cpr', 3588)
        self.wheel_base   = rospy.get_param('~wheel_base', 0.46)

        self.x = 0.0
        self.y = 0.0
        self.th = 0.0

        self.cnt_l = None
        self.cnt_r = None
        self.prev_cnt_l = None
        self.prev_cnt_r = None
        self.prev_time = None

        self.imu_yaw = 0.0
        self.imu_angular_z = 0.0

        rospy.Subscriber('/encoder_left',  Int32, self.encoder_left_callback,  queue_size=1)
        rospy.Subscriber('/encoder_right', Int32, self.encoder_right_callback, queue_size=1)
        rospy.Subscriber('/camera/imu', Imu, self.imu_callback, queue_size=1)

        self.odom_pub = rospy.Publisher('/odom', Odometry, queue_size=10)
        self.tf_broadcaster = tf2_ros.TransformBroadcaster()

        update_hz = rospy.get_param('~update_rate', 20.0)
        rospy.Timer(rospy.Duration(1.0 / update_hz), self.timer_callback)

        rospy.loginfo("[fused_odom_publisher] Initialized")

    def encoder_left_callback(self, msg):
        self.cnt_l = msg.data

    def encoder_right_callback(self, msg):
        self.cnt_r = msg.data

    def imu_callback(self, msg):
        q = msg.orientation
        _, _, self.imu_yaw = tf_conversions.transformations.euler_from_quaternion([
            q.x, q.y, q.z, q.w
        ])
        self.imu_angular_z = msg.angular_velocity.z

    def timer_callback(self, event):
        if None in [self.cnt_l, self.cnt_r]:
            return
        if None in [self.prev_cnt_l, self.prev_cnt_r, self.prev_time]:
            self.prev_cnt_l = self.cnt_l
            self.prev_cnt_r = self.cnt_r
            self.prev_time = event.current_real
            return

        current_time = event.current_real
        dt = (current_time - self.prev_time).to_sec()
        if dt <= 0:
            return

        # 1. Encoder 기반 거리 계산
        delta_l = self.cnt_l - self.prev_cnt_l
        delta_r = self.cnt_r - self.prev_cnt_r

        dist_l = (delta_l / self.encoder_cpr) * (2 * math.pi * self.wheel_radius)
        dist_r = (delta_r / self.encoder_cpr) * (2 * math.pi * self.wheel_radius)
        dist_center = (dist_r + dist_l) / 2.0

        # 2. Encoder 기반 회전량 추정
        delta_theta_encoder = (dist_r - dist_l) / self.wheel_base

        # 3. IMU 기반 yaw 보정
        delta_theta_imu = self.imu_angular_z * dt

        # 4. Encoder와 IMU 회전량 평균
        delta_theta = 0.8 * delta_theta_encoder + 0.2 * delta_theta_imu
        self.th += delta_theta

        dx = dist_center * math.cos(self.th)
        dy = dist_center * math.sin(self.th)

        self.x += dx
        self.y += dy

        # 5. 메시지 생성 및 퍼블리시
        odom_msg = Odometry()
        odom_msg.header.stamp = current_time
        odom_msg.header.frame_id = "odom"
        odom_msg.child_frame_id = "base_link"

        odom_msg.pose.pose.position.x = self.x
        odom_msg.pose.pose.position.y = self.y
        odom_msg.pose.pose.position.z = 0.0

        quat = tf_conversions.transformations.quaternion_from_euler(0, 0, self.th)
        odom_msg.pose.pose.orientation = Quaternion(*quat)

        odom_msg.twist.twist.linear.x = dist_center / dt
        odom_msg.twist.twist.angular.z = delta_theta / dt

        # covariance는 상황에 맞게 조정 가능
        odom_msg.pose.covariance[0] = 0.01
        odom_msg.pose.covariance[35] = 0.05

        t = TransformStamped()
        t.header.stamp = current_time
        t.header.frame_id = "odom"
        t.child_frame_id = "base_link"
        t.transform.translation.x = self.x
        t.transform.translation.y = self.y
        t.transform.translation.z = 0.0
        t.transform.rotation.x = quat[0]
        t.transform.rotation.y = quat[1]
        t.transform.rotation.z = quat[2]
        t.transform.rotation.w = quat[3]

        self.tf_broadcaster.sendTransform(t)
        self.odom_pub.publish(odom_msg)

        self.prev_cnt_l = self.cnt_l
        self.prev_cnt_r = self.cnt_r
        self.prev_time = current_time

    def run(self):
        rospy.spin()

if __name__ == '__main__':
    try:
        node = FusedOdometryPublisher()
        node.run()
    except rospy.ROSInterruptException:
        pass
