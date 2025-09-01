#!/usr/bin/env python3
import rospy
import serial
from std_msgs.msg import String

class SerialCommander:
    def __init__(self):
        # 시리얼 포트 및 속도 설정 (STM32에 맞게 수정)
        self.ser = serial.Serial('/dev/ttyACM1', 115200, timeout=1)

        # ROS 노드 초기화
        rospy.init_node('keyboard_to_serial')
        rospy.Subscriber('/cmd_key', String, self.callback)

        rospy.loginfo("Serial Commander Node Started. Listening on /cmd_key")

    def callback(self, msg):
        key = msg.data.upper()
        if key in ['W', 'A', 'S', 'D','X','O','P']:
            rospy.loginfo(f"Sending '{key}' to STM32")
            self.ser.write(key.encode())  # 문자 1개 전송
        else:
            rospy.logwarn(f"Ignored invalid key: {key}")

    def run(self):
        rospy.spin()
        self.ser.close()

if __name__ == '__main__':
    try:
        commander = SerialCommander()
        commander.run()
    except rospy.ROSInterruptException:
        pass
