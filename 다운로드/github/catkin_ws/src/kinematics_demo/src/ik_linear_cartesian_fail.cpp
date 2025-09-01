/**
 * ik_linear_cartesian.cpp
 *
 * [ Demo ]
 * `roslaunch {ROBOT}_moveit_config demo.launch`
 * `rosrun kinematics_demo ik_linear _robot:={PLANNING_GROUP}`
 *
 */
#include <ros/ros.h>
#include <moveit/move_group_interface/move_group_interface.h>
#include <moveit/planning_scene_interface/planning_scene_interface.h>
#include <moveit_visual_tools/moveit_visual_tools.h>
#include <trajectory_msgs/JointTrajectory.h>
#include <tf2_geometry_msgs/tf2_geometry_msgs.h>
#include <tf2_eigen/tf2_eigen.h>
#include <serial/serial.h>
#include <geometry_msgs/Pose.h>
#include <gazebo_msgs/LinkStates.h>

int pose_update = 0;



////////////////////////////////////////
// Serial 객체 생성
serial::Serial ser;

void initializeSerial()
{
    try
    {
        // Serial 포트 설정 (OpenCR에 맞는 포트 사용)
        ser.setPort("/dev/ttyACM0"); // OpenCR에 연결된 포트
        ser.setBaudrate(115200);    // Baudrate 설정 (OpenCR에 맞추기)
        serial::Timeout timeout = serial::Timeout::simpleTimeout(1000);
        ser.setTimeout(timeout);
        ser.open();
    }
    catch (serial::IOException &e)
    {
        // ROS_ERROR_STREAM("Unable to open port.");
        ROS_ERROR_STREAM("Unable to open port. Exception: " << e.what());
        exit(EXIT_FAILURE);
    }

    if (ser.isOpen())
    {
        ROS_INFO_STREAM("Serial Port initialized.");
    }
    else
    {
        ROS_ERROR_STREAM("Serial Port not opened.");
    }
}


void sendJointAnglesToOpenCR(const std::vector<double> &joint_angles)
{
    if (!ser.isOpen())
    {
        ROS_ERROR_STREAM("Serial Port not opened.");
        return;
    }

    std::stringstream data_stream;
    for (std::size_t i = 0; i < joint_angles.size(); ++i)
    {
        // 라디안을 도 단위로 변환
        double angle_in_degrees = joint_angles[i] * (180.0 / M_PI);

        // -180 ~ 180 범위로 정규화
        if (angle_in_degrees >= 0) {
            if(angle_in_degrees >= 360) {
                angle_in_degrees = fmod(angle_in_degrees, 360.0);
                if (angle_in_degrees > 180) angle_in_degrees = 360.0 - angle_in_degrees;
                else angle_in_degrees = angle_in_degrees;
            }
            else {
                if (angle_in_degrees > 180) angle_in_degrees = 360.0 - angle_in_degrees;
                else angle_in_degrees = angle_in_degrees;
            }
        }
        else {
            if(angle_in_degrees <= -360) {
                angle_in_degrees = fmod(angle_in_degrees, 360.0);
                if (angle_in_degrees < -180) angle_in_degrees = 360.0 + angle_in_degrees;
                else angle_in_degrees = angle_in_degrees;
            }
            else {
                if (angle_in_degrees < -180) angle_in_degrees = 360.0 + angle_in_degrees;
                else angle_in_degrees = angle_in_degrees;
            }
        }
        

        data_stream << "angle" << i << ":" << angle_in_degrees;
        if (i < joint_angles.size() - 1)
        {
            data_stream << ",";
        }
    }
    data_stream << "\n";

    ser.write(data_stream.str());
    ROS_INFO_STREAM("Sent joint angles to OpenCR: " << data_stream.str());
}


/////////////////////////////////////////






// Pose 콜백 함수
class PoseSubscriber
{
private:
    std::vector<geometry_msgs::Pose>& waypoints_;

public:
    PoseSubscriber(std::vector<geometry_msgs::Pose> &waypoints) : waypoints_(waypoints) {}
    void poseCallback(const geometry_msgs::Pose::ConstPtr &msg)
    {
        if (pose_update == 0) pose_update = 1;

        ROS_INFO("Received target pose!");

        // waypoints[1]에 Pose의 xyz 값 저장
        waypoints_[1].position.x = msg->position.x;
        waypoints_[1].position.y = msg->position.y;
        waypoints_[1].position.z = msg->position.z;

        // Waypoints의 갱신된 값을 출력 (디버깅용)
        ROS_INFO("Updated waypoints[1] -> x: %f, y: %f, z: %f",
                waypoints_[1].position.x,
                waypoints_[1].position.y,
                waypoints_[1].position.z);
    }
};




// Pose 콜백 함수
class LinkStatesSubscriber
{
private:
    std::vector<geometry_msgs::Pose>& waypoints_;

public:
    LinkStatesSubscriber(std::vector<geometry_msgs::Pose> &waypoints) : waypoints_(waypoints) {}
    void linkstatesCallback(const gazebo_msgs::LinkStates::ConstPtr &msg)
    {
        std::string target_link_name = "manipulator::link5_1";  // 'robot'은 URDF에 정의된 로봇 이름
        auto it = std::find(msg->name.begin(), msg->name.end(), target_link_name);
        if (it != msg->name.end()) {
            int index = std::distance(msg->name.begin(), it);
            waypoints_[0] = msg->pose[index];
            ROS_INFO("Updated waypoints[0] -> x: %f, y: %f, z: %f",
                    waypoints_[0].position.x, waypoints_[0].position.y, waypoints_[0].position.z);
        } else {
            ROS_WARN("Link '%s' not found in /gazebo/link_states", target_link_name.c_str());
        }



    }
};





namespace rvt = rviz_visual_tools;

void convert_JointTraj_to_PoseTraj(
    std::vector<geometry_msgs::Pose> &path,
    const robot_state::RobotStatePtr &rs,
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

// Linear interpolation between two position of poses
void linear_interpolation(
    std::vector<geometry_msgs::Pose> &path,
    const geometry_msgs::Pose &pose1,
    const geometry_msgs::Pose &pose2,
    int n_points)
{
    path.clear();
    double dx = (pose2.position.x - pose1.position.x) / (n_points - 1);
    double dy = (pose2.position.y - pose1.position.y) / (n_points - 1);
    double dz = (pose2.position.z - pose1.position.z) / (n_points - 1);
    for (int i = 0; i < n_points; i++)
    {
        geometry_msgs::Pose pose = pose1;
        pose.position.x += i * dx;
        pose.position.y += i * dy;
        pose.position.z += i * dz;
        path.push_back(pose);
    }
    path.push_back(pose2);
}

int main(int argc, char **argv)
{
    initializeSerial();
    ros::init(argc, argv, "ik_linear");
    ros::NodeHandle nh("/ik_linear");
    ros::AsyncSpinner spinner(4); // Use 4 threads
    spinner.start();
    static const std::string LOGNAME = "ik_linear";

    // rosrun kinematics_dmeo ik_linear _robot:=puma_560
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


    // Visualization
    std::string base_frame = "base_link";
    moveit_visual_tools::MoveItVisualTools visual_tools(base_frame);
    visual_tools.deleteAllMarkers();
    visual_tools.loadRemoteControl();

    // Setup for planning
    moveit::planning_interface::MoveGroupInterface move_group(planning_group);
    moveit::planning_interface::PlanningSceneInterface planning_scene_interface;
    move_group.setWorkspace(-0.76, -0.76, 0, 0.76, 0.76, 0.86);
    // RRT 플래너 설정
    move_group.setPlannerId("RRT");

    // 원하는 계획 시간 설정 (필요 시)
    move_group.setPlanningTime(10.0);


    // Setup for IK
    robot_state::RobotStatePtr kinematic_state(move_group.getCurrentState());
    const robot_state::JointModelGroup *joint_model_group = kinematic_state->getJointModelGroup(planning_group);

    // Placeholder for joint values
    std::vector<double> joint_values(joint_model_group->getVariableCount());




    geometry_msgs::Pose target_pose1;
    target_pose1.position.x = 0.165;
    target_pose1.position.y = 0.0;
    target_pose1.position.z = 0.86;
    tf2::Quaternion target_quat(tf2::Vector3(1.0, 1.0, 1.0), M_PI);
    target_pose1.orientation = tf2::toMsg(target_quat);
    int num_waypoints = 2;
    // setFromIK 함수가 입력을 Pose로만 받아서, PoseStamped가 아니라 Pose로 작성함.
    std::vector<geometry_msgs::Pose> waypoints(num_waypoints, target_pose1);

    waypoints[1].position.x = 0.3;
    waypoints[1].position.y = 0.3;
    waypoints[1].position.z = 0.6;


    //pose 구독자 생성
    PoseSubscriber pose_subscriber(waypoints);
    ros::Subscriber pose_sub = nh.subscribe("/target_pose", 10, &PoseSubscriber::poseCallback, &pose_subscriber);

    LinkStatesSubscriber linkstates_subscriber(waypoints);
    ros::Subscriber link_states_sub = nh.subscribe("/gazebo/link_states", 10, &LinkStatesSubscriber::linkstatesCallback, &linkstates_subscriber);


    // Waypoints: Sqaure trajectory
    
    if (planning_group.compare("arm") == 0)
    {       
        

        //기존회전
        // tf2::Quaternion target_quat(tf2::Vector3(1.0, 0.0, 0.0), M_PI);
        // target_pose1.orientation = tf2::toMsg(target_quat);


        // // 쿼터니언 조합으로 복합회전구현
        tf2::Quaternion q_x, q_y, q_z;

        // 각 축에 대해 쿼터니언 생성
        q_x.setRotation(tf2::Vector3(1.0, 0.0, 0.0), M_PI/4); // x축 기준 90° 회전
        q_y.setRotation(tf2::Vector3(0.0, 1.0, 0.0), 0); // y축 기준 60° 회전
        q_z.setRotation(tf2::Vector3(0.0, 0.0, 1.0), M_PI/4); // z축 기준 45° 회전

        // 복합 회전 (순차적 곱셈)
        tf2::Quaternion combined_quat = q_x * q_y * q_z;
        combined_quat.normalize();  // 정규화
        tf2::Quaternion target_quat = combined_quat;
        // target_pose1.orientation = tf2::toMsg(target_quat);
/////////////////////////////////////////////////////////

    }
    else
    {
        ROS_ERROR_STREAM_NAMED(LOGNAME, "Unsupported planning group: " << planning_group);
        return 1;
    }

    // waypoints[1].position.z -= dz;
    // waypoints[1].position.x -= dx;
    // waypoints[2].position.x -= dx;
    // waypoints[2].position.z -= dz;
    // waypoints[2].position.y += dy;
    // waypoints[3].position.y += dy;



    // For waypoint visualization
    std::vector<geometry_msgs::Pose> straight_line = waypoints;
    // straight_line.push_back(waypoints[0]);



    visual_tools.deleteAllMarkers();
    for (std::size_t i = 0; i < num_waypoints; i++)
    {
        visual_tools.publishAxisLabeled(waypoints[i], "waypoint" + std::to_string(i));
    }
    visual_tools.publishPath(waypoints, rvt::RED, rvt::SMALL);
    visual_tools.trigger();



    // Demo
    int i = 0;
    while (ros::ok())
    {
        // while(pose_update == 0) {}
        // pose_update = 1;

        // int next_i = (i + 1) % num_waypoints;
        // ROS_INFO("< Planning waypoint from %d to %d >", i, next_i);
        move_group.setStartStateToCurrentState();


        visual_tools.deleteAllMarkers();
        for (std::size_t i = 0; i < num_waypoints; i++)
        {
            visual_tools.publishAxisLabeled(waypoints[i], "waypoint" + std::to_string(i));
        }
        visual_tools.publishPath(waypoints, rvt::RED, rvt::SMALL);
        visual_tools.trigger();



        // IK
        const unsigned int attempts = 10;
        const double timeout = 1.0;     // original  = 0.1
        
        bool found_ik = kinematic_state->setFromIK(joint_model_group, waypoints[1], timeout);
        if (found_ik)
        {
            kinematic_state->copyJointGroupPositions(joint_model_group, joint_values);
            for (std::size_t j = 0; j < joint_values.size(); ++j)
            {
                ROS_INFO("\t(IK solution of way) Joint %zu: %f", j, joint_values[j]);
            }
            Eigen::Vector3d reference_point_position(0.0, 0.0, 0.0);
            Eigen::MatrixXd jacobian;
            kinematic_state->getJacobian(
                joint_model_group,
                kinematic_state->getLinkModel(joint_model_group->getLinkModelNames().back()),
                reference_point_position,
                jacobian);
            ROS_INFO_STREAM("Jacobian: \n" << jacobian);
        }
        else
        {
            ROS_WARN("Did not find IK solution");
        }

        // Pose -> PoseStamped
        // geometry_msgs::PoseStamped pose_stamped;
        // pose_stamped.header.frame_id = move_group.getPlanningFrame();
        // pose_stamped.pose = waypoints[0];

        // Linear interpolation of Position
        std::vector<geometry_msgs::Pose> waypoints_lin;
        linear_interpolation(waypoints_lin, waypoints[0], waypoints[1], 10);

        // Motion planning
        moveit_msgs::RobotTrajectory trajectory;
        double fraction = -1.0;  // -1.0 is error
        for (std::size_t attempts_ = 30; attempts_ > 0; attempts_--)
        {
            fraction = move_group.computeCartesianPath(
                waypoints_lin,
                0.05,  // eef_step   0.05
                // 0.0,   // jump_threshold
                trajectory
            );
            if (fraction > 0.0) {break;}
        }

        // 🔥 추가: 시간 정보 보정
        if (fraction > 0.0)
        {
            double time_from_start = 0.0;
            double time_step = 0.1;  // 각 점 사이의 시간 간격 (0.5초 권장)

            for (size_t i = 0; i < trajectory.joint_trajectory.points.size(); ++i)
            {
                trajectory.joint_trajectory.points[i].time_from_start = ros::Duration(time_from_start);
                time_from_start += time_step;
            }
        }
/////////////////////////
        

        ROS_INFO("Cartesian path (%.2f%% acheived)", fraction * 100.0);
        moveit::planning_interface::MoveGroupInterface::Plan my_plan;
        if (fraction > 0.95)
        {
            // Path visualization
            std::vector<geometry_msgs::Pose> eef_path;
            convert_JointTraj_to_PoseTraj(
                eef_path,
                kinematic_state,
                planning_group,
                trajectory.joint_trajectory);
            // visual_tools.publishPath(eef_path, rvt::LIME_GREEN, rvt::SMALL);
            // for (std::size_t i = 0; i < num_waypoints; ++i)
            // {
            //     visual_tools.publishAxisLabeled(waypoints[i], "waypoint" + std::to_string(i));
            // }
            // visual_tools.publishPath(straight_line, rvt::RED, rvt::SMALL);
            // visual_tools.trigger();

            // Result
            ROS_INFO("Planning successful");
            my_plan.trajectory_ = trajectory;
            move_group.execute(my_plan);
            ROS_INFO("Moving successful");

            // Last joints
            trajectory_msgs::JointTrajectoryPoint last_point = trajectory.joint_trajectory.points.back();
            for (std::size_t i = 0; i < last_point.positions.size(); ++i)
            {
                ROS_INFO("\t(Current) Joint %zu: %f", i, last_point.positions[i]);
            }

            //opencr로 전송
            std::vector<double> joint_angles = last_point.positions;
            sendJointAnglesToOpenCR(joint_angles);


            
            // straight_line.push_back(waypoints[0]);
            // waypoints[0] = waypoints[1];
        }
        else
        {
            ROS_WARN("Planning failed");
            ROS_INFO("Updated waypoints[0] -> x: %f, y: %f, z: %f",
                waypoints[0].position.x,
                waypoints[0].position.y,
                waypoints[0].position.z);
            ROS_INFO("Updated waypoints[1] -> x: %f, y: %f, z: %f",
                waypoints[1].position.x,
                waypoints[1].position.y,
                waypoints[1].position.z);
        }
        // Indexing
        ROS_INFO("-----------------\n");
    }
    ros::waitForShutdown();
    return 0;
}