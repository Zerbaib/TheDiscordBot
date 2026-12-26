CREATE TABLE IF NOT EXISTS reminders (
    id INT AUTO_INCREMENT PRIMARY KEY,
    userID BIGINT UNSIGNED NOT NULL,
    guildID BIGINT UNSIGNED NOT NULL,
    channelID BIGINT UNSIGNED NOT NULL,
    content TEXT NOT NULL,
    createdAt INT NOT NULL,
    remindAt INT NOT NULL,
    INDEX idx_reminders_user (userID),
    INDEX idx_reminders_time (remindAt)
);
