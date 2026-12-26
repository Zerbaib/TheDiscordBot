CREATE TABLE IF NOT EXISTS role_panels (
    id INT AUTO_INCREMENT PRIMARY KEY,
    guildID BIGINT UNSIGNED NOT NULL,
    channelID BIGINT UNSIGNED NOT NULL,
    messageID BIGINT UNSIGNED NOT NULL,
    INDEX idx_role_panels_guild (guildID),
    UNIQUE KEY uq_role_panels_message (messageID)
);

CREATE TABLE IF NOT EXISTS role_panel_roles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    panelID INT NOT NULL,
    roleID BIGINT UNSIGNED NOT NULL,
    label VARCHAR(80) NOT NULL,
    emoji VARCHAR(64),
    UNIQUE KEY uq_role_panel_roles (panelID, roleID)
);
