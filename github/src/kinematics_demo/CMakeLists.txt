cmake_minimum_required(VERSION 3.0.2)
project(kinematics_demo)

set(CMAKE_CXX_STANDARD 14)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(catkin REQUIRED COMPONENTS
  roscpp
  std_msgs
  trajectory_msgs
  sensor_msgs
  interactive_markers
  visualization_msgs
  moveit_core
  moveit_ros_planning_interface
  moveit_visual_tools
  rviz_visual_tools
  traj_plan
)

find_package(Eigen3 REQUIRED)

find_package(serial REQUIRED)
link_directories(/opt/ros/noetic/lib)

###################################
## catkin specific configuration ##
###################################
catkin_package(
  INCLUDE_DIRS
    ${THIS_PACKAGE_INCLUDE_DIRS}
  LIBRARIES
  CATKIN_DEPENDS
    trajectory_msgs
    sensor_msgs
    interactive_markers
    visualization_msgs
    moveit_core
    moveit_ros_planning_interface
    moveit_visual_tools
  DEPENDS
    EIGEN3
    serial
)

###########
## Build ##
###########
include_directories(SYSTEM
  ${THIS_PACKAGE_INCLUDE_DIRS}
  ${catkin_INCLUDE_DIRS} ${Boost_INCLUDE_DIR} ${EIGEN3_INCLUDE_DIRS}
  ${traj_plan_INCLUDE_DIRS}
)
include_directories(include ${catkin_INCLUDE_DIRS})

add_executable(fk_node src/fk_main.cpp)
target_link_libraries(fk_node
  ${catkin_LIBRARIES}
)

add_executable(ik_node src/ik_main.cpp)
target_link_libraries(ik_node
  ${catkin_LIBRARIES}
)

add_executable(ik_linear src/ik_linear_cartesian.cpp)
target_link_libraries(ik_linear
  ${catkin_LIBRARIES}
  serial
)

add_executable(mk_test src/test.cpp)
target_link_libraries(mk_test
  ${catkin_LIBRARIES}
  serial
)

add_executable(mk_pub src/pub.cpp)
target_link_libraries(mk_pub
  ${catkin_LIBRARIES}
  serial
)

add_executable(mk_cartesian src/test_cartesian.cpp)
target_link_libraries(mk_cartesian
  ${catkin_LIBRARIES}
)

add_executable(mk_cartesian_mobile src/test_cartesian_mobile.cpp)
target_link_libraries(mk_cartesian_mobile
  ${catkin_LIBRARIES}
)

add_executable(mk_low src/test_low_control.cpp)
target_link_libraries(mk_low
  ${catkin_LIBRARIES}
)

add_executable(mk_low_mobile src/test_low_control_mobile.cpp)
target_link_libraries(mk_low_mobile
  ${catkin_LIBRARIES}
)

add_executable(singularity src/singularity.cpp)
# target_include_directories(singularity PUBLIC
#   ${CMAKE_CURRENT_SOURCE_DIR}/include/kinematics_demo
# )
target_link_libraries(singularity
  ${catkin_LIBRARIES}
)

# # catkin_add_gtest(so3_test test/so3_test.cpp)
# catkin_add_executable_with_gtest(so3_test test/so3_test.cpp)
# target_link_libraries(so3_test
#   ${catkin_LIBRARIES}
# )

# # catkin_add_gtest(se3_test test/se3_test.cpp)
# catkin_add_executable_with_gtest(se3_test test/se3_test.cpp)
# target_link_libraries(se3_test
#   ${catkin_LIBRARIES}
# )
