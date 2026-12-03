-- 建立北護大課程資料表
CREATE TABLE courses (
    id INT AUTO_INCREMENT PRIMARY KEY,
    course_code VARCHAR(20) NOT NULL COMMENT '編號',
    teacher_name VARCHAR(100) NOT NULL COMMENT '教授名稱',
    course_name VARCHAR(100) NOT NULL COMMENT '科目名稱',
    credits INT NOT NULL COMMENT '學分數',
    class_weeks VARCHAR(20) NOT NULL COMMENT '上課週次',
    course_type VARCHAR(50) COMMENT '課別名稱',
    classroom VARCHAR(50) COMMENT '上課地點',
    class_day VARCHAR(10) COMMENT '上課星期',
    class_period VARCHAR(20) COMMENT '上課節次',
    timetable_name VARCHAR(50) COMMENT '課表名稱',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);