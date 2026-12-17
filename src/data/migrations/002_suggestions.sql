ALTER TABLE guilds ADD COLUMN IF NOT EXISTS suggestion_channel BIGINT UNSIGNED;

CREATE TABLE IF NOT EXISTS suggestions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    guildID BIGINT UNSIGNED NOT NULL,
    number INT NOT NULL,
    channelID BIGINT UNSIGNED NOT NULL,
    messageID BIGINT UNSIGNED NOT NULL,
    authorID BIGINT UNSIGNED NOT NULL,
    content TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'open',
    createdAt INT NOT NULL,
    reviewerID BIGINT UNSIGNED,
    reason TEXT,
    UNIQUE KEY uq_suggestions_number (guildID, number),
    UNIQUE KEY uq_suggestions_message (messageID)
);

CREATE TABLE IF NOT EXISTS suggestion_votes (
    suggestionID INT NOT NULL,
    userID BIGINT UNSIGNED NOT NULL,
    vote TINYINT NOT NULL,
    PRIMARY KEY (suggestionID, userID)
);
