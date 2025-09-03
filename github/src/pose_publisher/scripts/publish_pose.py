#!/usr/bin/env python3

import rospy
from geometry_msgs.msg import Pose
import tf

def publish_pose():
    rospy.init_node('pose_publisher', anonymous=True)
    pose_pub = rospy.Publisher('/target_pose', Pose, queue_size=10)
    rate = rospy.Rate(10)  # 10Hz

    while not rospy.is_shutdown():
        pose_msg = Pose()

        # 좌표 (x, y, z)
        pose_msg.position.x = 1.0
        pose_msg.position.y = 2.0
        pose_msg.position.z = 0.5

        # 오일러 각도 (roll, pitch, yaw) -> 쿼터니언(qx, qy, qz, qw)
        roll = 0.0
        pitch = 0.0
        yaw = 1.57  # 90도 회전

        quaternion = tf.transformations.quaternion_from_euler(roll, pitch, yaw)

        pose_msg.orientation.x = quaternion[0]
        pose_msg.orientation.y = quaternion[1]
        pose_msg.orientation.z = quaternion[2]
        pose_msg.orientation.w = quaternion[3]

        pose_pub.publish(pose_msg)
        rospy.loginfo("Published Pose: Position (%.2f, %.2f, %.2f), Orientation (%.2f, %.2f, %.2f, %.2f)" %
                      (pose_msg.position.x, pose_msg.position.y, pose_msg.position.z,
                       pose_msg.orientation.x, pose_msg.orientation.y, pose_msg.orientation.z, pose_msg.orientation.w))

        rate.sleep()

if __name__ == '__main__':
    try:
        publish_pose()
    except rospy.ROSInterruptException:
        pass
