/**
 * ik_main.cpp
 *
 * [ Demo ]
 * `roslaunch {ROBOT}_moveit_config demo.launch`
 * `rosrun kinematics_demo ik_node _robot:={PLANNIG_GROUP}`
 *
 */
#include <ros/ros.h>
#include <moveit/move_group_interface/move_group_interface.h>   //Moveit의 주요 API로 로봇을 제어
#include <moveit/planning_scene_interface/planning_scene_interface.h>   //환경과의 상호작용 다룸
#include <moveit_visual_tools/moveit_visual_tools.h>    //Rviz를 사용한 시각화 도구
#include <trajectory_msgs/JointTrajectory.h>    // 경로 데이터 다룸
#include <tf2_geometry_msgs/tf2_geometry_msgs.h>    // 아래 라이브러리(eigen)와 함께 좌표변환과 선형대수 관련 기능 제고
#include <tf2_eigen/tf2_eigen.h>

namespace rvt = rviz_visual_tools;

void convert_JointTraj_to_PoseTraj(     //관절 궤적(joint trajectory)를 데카르트 궤적(pose)로 변환
    std::vector<geometry_msgs::Pose> &path,
    const robot_state::RobotStatePtr &rs,   //RobotState 객체에 관절 상태를 설정
    const std::string &planning_group,
    const trajectory_msgs::JointTrajectory &joint_traj)
{
    path.clear();
    const moveit::core::JointModelGroup *jmg = rs->getJointModelGroup(planning_group);
    const std::string &eef_name = jmg->getLinkModelNames().back();
    // Joint trajectory to Cartesian path (i == trajectory length)
    for (int i = 0; i < joint_traj.points.size(); i++)
    {
        // Joint trajectory to robot state
        rs->setJointGroupPositions(jmg, joint_traj.points[i].positions);
        // Get the position of the end-effector from the RobotState
        Eigen::Affine3d eef_transformation = rs->getGlobalLinkTransform(eef_name);
        geometry_msgs::Pose eef_pose = Eigen::toMsg(eef_transformation);
        path.push_back(eef_pose);
    }
}

int main(int argc, char **argv)
{
    ros::init(argc, argv, "ik_node");
    ros::NodeHandle nh("/ik_node");
    ros::AsyncSpinner spinner(4); // Use 4 threads
    spinner.start();
    static const std::string LOGNAME = "ik_node";

    // rosrun kinematics_demo ik_node _robot:=puma_560
    std::string planning_group;
    if (nh.getParam("robot", planning_group))
    {
        ROS_INFO_STREAM_NAMED(LOGNAME, "Using planning group: " << planning_group);
    }
    else
    {
        ROS_ERROR_STREAM_NAMED(LOGNAME, "No planning group specified");
        return 1;
    }

    // Waypoints: Sqaure trajectory
    geometry_msgs::Pose target_pose1;
    double dx, dy, dz;
    if (planning_group.compare("arm") == 0) // mk_arm 추가
    {
    target_pose1.position.x = 0.2;
    target_pose1.position.y = 0.2;
    target_pose1.position.z = 0.5;

    //////////////////////////////////////////////////////////////////////////////////////
    // 기존 회전
    // tf2::Quaternion target_quat(tf2::Vector3(0.0, 0.0, 1.0), M_PI);  
    // tf2::Quaternion target_quat(tf2::Vector3(0.0, 0.0, 1.0), 0);

    // 오일러 각 복합회전
    // #include <tf2/LinearMath/Quaternion.h>
    // #include <tf2/LinearMath/Matrix3x3.h>

    // double roll = M_PI / 2;  // x축 기준 90° 회전
    // double pitch = M_PI / 3; // y축 기준 60° 회전
    // double yaw = M_PI / 4;   // z축 기준 45° 회전

    // tf2::Quaternion target_quat;
    // target_quat.setRPY(roll, pitch, yaw);  // 오일러 각도 -> 쿼터니언 변환


    // // 쿼터니언 조합으로 복합회전구현
    tf2::Quaternion q_x, q_y, q_z;

    // 각 축에 대해 쿼터니언 생성
    q_x.setRotation(tf2::Vector3(1.0, 0.0, 0.0), M_PI/4); // x축 기준 90° 회전
    q_y.setRotation(tf2::Vector3(0.0, 1.0, 0.0), 0); // y축 기준 60° 회전
    q_z.setRotation(tf2::Vector3(0.0, 0.0, 1.0), M_PI/4); // z축 기준 45° 회전

    // 복합 회전 (순차적 곱셈)
    tf2::Quaternion combined_quat = q_x * q_y * q_z;
    combined_quat.normalize();  // 정규화
    // tf2::Quaternion target_quat = combined_quat;
    // target_pose1.orientation = tf2::toMsg(target_quat);
    /////////////////////////////////////////////////////////////////////////////

    
    dz = -0.2;
    dx = 0.2;
    dy = -0.2;
    }
    else if (planning_group.compare("manipulator_mobile") == 0) // 
    {
    target_pose1.position.x = 0.9;
    target_pose1.position.y = 0.2;
    target_pose1.position.z = 1.2;
    tf2::Quaternion target_quat(tf2::Vector3(0.0, 1.0, 1.0), M_PI);
    target_pose1.orientation = tf2::toMsg(target_quat);
    dz = -0.4;
    dx = -0.2;
    dy = -0.2;
    }
    else
    {
        ROS_ERROR_STREAM_NAMED(LOGNAME, "Unsupported planning group: " << planning_group);
        return 1;
    }

    int num_waypoints = 4;
    // setFromIK 함수가 입력을 Pose로만 받아서, PoseStamped가 아니라 Pose로 작성함.
    std::vector<geometry_msgs::Pose> waypoints(num_waypoints, target_pose1);
    waypoints[1].position.x += dx;
    waypoints[2].position.x += dx;
    waypoints[2].position.y += dy;
    waypoints[3].position.y += dy;
    // For waypoint visualization
    std::vector<geometry_msgs::Pose> straight_line = waypoints;
    straight_line.push_back(waypoints[0]);

    // Visualization
    std::string base_frame = "base_link";
    moveit_visual_tools::MoveItVisualTools visual_tools(base_frame);
    visual_tools.deleteAllMarkers();
    visual_tools.loadRemoteControl();

    // Setup for planning
    moveit::planning_interface::MoveGroupInterface move_group(planning_group);
    moveit::planning_interface::PlanningSceneInterface planning_scene_interface;
    move_group.setWorkspace(-2, -2, -0.5, 2, 2, 3);

    // Setup for IK
    robot_state::RobotStatePtr kinematic_state(move_group.getCurrentState());
    const robot_state::JointModelGroup *joint_model_group = kinematic_state->getJointModelGroup(planning_group);

    // Placeholder for joint values
    std::vector<double> target_joints(joint_model_group->getVariableCount());

    // Demo
    int i = 0;
    while (ros::ok())
    {
        ROS_INFO("< Planning to waypoint %d >", i);

        // IK
        const unsigned int attempts = 10;
        const double timeout = 0.1;
        bool found_ik = kinematic_state->setFromIK(joint_model_group, waypoints[i], timeout);
        if (found_ik)
        {
            kinematic_state->copyJointGroupPositions(joint_model_group, target_joints);
            for (std::size_t i = 0; i < target_joints.size(); ++i)
            {
                ROS_INFO("\t(IK solution) Joint %zu: %f", i, target_joints[i]);
            }
            Eigen::Vector3d reference_point_position(0.0, 0.0, 0.0);
            Eigen::MatrixXd jacobian;
            kinematic_state->getJacobian(
                joint_model_group,
                kinematic_state->getLinkModel(joint_model_group->getLinkModelNames().back()),
                reference_point_position,
                jacobian);
            ROS_INFO_STREAM("Jacobian: \n"
                            << jacobian);
        }
        else
        {
            ROS_WARN("Did not find IK solution");
        }

        // // Motion planning
        // move_group.setJointValueTarget(target_joints);
        // moveit::planning_interface::MoveGroupInterface::Plan my_plan;
        // bool success = (move_group.plan(my_plan) == moveit::planning_interface::MoveItErrorCode::SUCCESS);
        // if (success)
        // {
        //     // Path visualization
        //     std::vector<geometry_msgs::Pose> eef_path;
        //     convert_JointTraj_to_PoseTraj(
        //         eef_path,
        //         kinematic_state,
        //         planning_group,
        //         my_plan.trajectory_.joint_trajectory);
        //     visual_tools.publishPath(eef_path, rvt::LIME_GREEN, rvt::SMALL);
        //     for (std::size_t i = 0; i < num_waypoints; ++i)
        //     {
        //         visual_tools.publishAxisLabeled(waypoints[i], "waypoint" + std::to_string(i));
        //     }
        //     visual_tools.publishPath(straight_line, rvt::RED, rvt::SMALL);
        //     visual_tools.trigger();

        //     // Result
        //     ROS_INFO("Planning successful");
        //     ROS_INFO("Planning time: %.4f sec", my_plan.planning_time_);
        //     move_group.execute(my_plan);
        //     ROS_INFO("Moving successful");

        //     // Last joints
        //     trajectory_msgs::JointTrajectoryPoint last_point = my_plan.trajectory_.joint_trajectory.points.back();
        //     for (std::size_t i = 0; i < last_point.positions.size(); ++i)
        //     {
        //         ROS_INFO("\t(Current) Joint %d: %f", i, last_point.positions[i]);
        //     }
        // }
        // else
        // {
        //     ROS_WARN("Planning failed");
        // }



        std::vector<geometry_msgs::Pose> waypoints;

        // 시작점 추가
        geometry_msgs::Pose start_pose = move_group.getCurrentPose().pose;
        waypoints.push_back(start_pose);

        // 목표점 추가 (직선 이동 목표)
        geometry_msgs::Pose target_pose = start_pose;
        target_pose.position.x += 0.1; // x축으로 0.1m 이동
        target_pose.position.z += 0.1; // z축으로 0.1m 이동
        waypoints.push_back(target_pose);

        // 직선 경로 생성
        moveit_msgs::RobotTrajectory trajectory;
        // const double jump_threshold = 0.0;  // 점프 방지 임계값 (0: 제한 없음)
        const double eef_step = 0.01;       // 엔드 이펙터의 이동 간격 (m)

        double fraction = move_group.computeCartesianPath(
            waypoints,       // 경로점 벡터
            eef_step,        // 간격 (0.01m)
            // jump_threshold,  // 점프 임계값, 더 이상 사용되지 않음
            trajectory       // 결과 경로`
        );

        if (fraction == 1.0) {
            ROS_INFO("Cartesian path computed successfully.");
            moveit::planning_interface::MoveGroupInterface::Plan cartesian_plan;
            cartesian_plan.trajectory_ = trajectory;

            // 계획 실행
            move_group.execute(cartesian_plan);
        } else {
            ROS_WARN("Could not compute full Cartesian path. Success rate: %.2f%%", fraction * 100.0);
        }


        // Indexing
        i = (i + 1) % num_waypoints;
        ROS_INFO("-----------------\n");
    }
    ros::waitForShutdown();
    return 0;
}