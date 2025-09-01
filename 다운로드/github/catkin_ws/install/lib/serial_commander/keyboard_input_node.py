#!/usr/bin/env python3
import rospy
import pygame
from std_msgs.msg import String

def main():
    rospy.init_node('keyboard_input_node')
    pub = rospy.Publisher('/cmd_key', String, queue_size=10)

    pygame.init()
    screen = pygame.display.set_mode((200, 200))
    pygame.display.set_caption("Keyboard Input for STM32")

    rospy.loginfo("Use W/A/S/D/X/O/P keys. Press ESC to quit.")

    valid_keys = [
        pygame.K_w, pygame.K_a, pygame.K_s, pygame.K_d,
        pygame.K_x, pygame.K_o, pygame.K_p
    ]

    while not rospy.is_shutdown():
        for event in pygame.event.get():
            if event.type == pygame.KEYDOWN:
                key = event.key
                if key == pygame.K_ESCAPE:
                    rospy.signal_shutdown("ESC pressed")
                elif key in valid_keys:
                    char = chr(key).upper()
                    pub.publish(String(data=char))
                    rospy.loginfo(f"Sent: {char}")

        pygame.time.wait(50)

if __name__ == '__main__':
    try:
        main()
    except rospy.ROSInterruptException:
        pass
