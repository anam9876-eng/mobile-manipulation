execute_process(COMMAND "/home/minwoo/catkin_ws/build/multimaster_fkie/fkie_node_manager_daemon/catkin_generated/python_distutils_install.sh" RESULT_VARIABLE res)

if(NOT res EQUAL 0)
  message(FATAL_ERROR "execute_process(/home/minwoo/catkin_ws/build/multimaster_fkie/fkie_node_manager_daemon/catkin_generated/python_distutils_install.sh) returned error code ")
endif()
