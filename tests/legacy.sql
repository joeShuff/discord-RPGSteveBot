-- A save file written by the original SteveBot's own code.
BEGIN TRANSACTION;
CREATE TABLE character (
	id INTEGER NOT NULL, 
	created_at VARCHAR(255), 
	is_active INTEGER, 
	character_image VARCHAR(255), 
	character_name VARCHAR(255), 
	character_slug VARCHAR(255), 
	owner_id VARCHAR(255), 
	guild_id VARCHAR(255), 
	xp INTEGER, 
	level INTEGER, 
	strength INTEGER, 
	education INTEGER, 
	power INTEGER, 
	size INTEGER, 
	dexterity INTEGER, 
	constitution INTEGER, 
	appearance INTEGER, 
	intelligence INTEGER, 
	hitpoints_max INTEGER, 
	hitpoints_curr INTEGER, 
	stability_max INTEGER, 
	stability_curr INTEGER, 
	start_of_day_stability INTEGER, 
	unstable INTEGER, 
	insane INTEGER, 
	free_improvements INTEGER, 
	speed INTEGER, 
	PRIMARY KEY (id)
);
INSERT INTO "character" VALUES(1,'1626000000',1,'','Bruno Seymour','bruno','101','403277441650393099',436,5,50,50,50,50,50,50,50,50,20,20,80,63,80,0,0,0,60);
INSERT INTO "character" VALUES(2,'1626000001',1,'','Caydrel','caydrel','102','403277441650393099',434,5,50,50,50,50,50,50,50,50,20,20,80,80,80,0,0,0,60);
INSERT INTO "character" VALUES(3,'1626000002',1,'','Zombie Pigman','zombie','NPC','403277441650393099',0,1,50,50,50,50,50,50,50,50,20,20,80,80,80,0,0,0,60);
CREATE TABLE character_initiative (
	id INTEGER NOT NULL, 
	guild VARCHAR(255), 
	character_id INTEGER, 
	init_result VARCHAR(255), 
	roll_result INTEGER, 
	PRIMARY KEY (id)
);
INSERT INTO "character_initiative" VALUES(1,'403277441650393099',1,'d60 = 4',4);
CREATE TABLE guild_game (
	id INTEGER NOT NULL, 
	game_created_at VARCHAR(255), 
	guild VARCHAR(255), 
	active INTEGER, 
	live_initiative INTEGER, 
	initiative_title VARCHAR(255), 
	initiative_message INTEGER, 
	PRIMARY KEY (id)
);
INSERT INTO "guild_game" VALUES(1,'1798415665197','403277441650393099',1,1,'old',5);
CREATE TABLE improvement_requests (
	id INTEGER NOT NULL, 
	character_id INTEGER, 
	improvement_message INTEGER, 
	PRIMARY KEY (id)
);
CREATE TABLE skill (
	id INTEGER NOT NULL, 
	character_id INTEGER, 
	synonyms VARCHAR(255), 
	skill_name VARCHAR(255), 
	pass_level INTEGER, 
	modifier VARCHAR(255), 
	passed_prev INTEGER, 
	PRIMARY KEY (id)
);
INSERT INTO "skill" VALUES(1,1,'alch','Alchemy',25,'EDU',NULL);
INSERT INTO "skill" VALUES(2,1,'appr','Appraise',15,'EDU',NULL);
INSERT INTO "skill" VALUES(3,1,'arch','Archaeology',20,'EDU',NULL);
INSERT INTO "skill" VALUES(4,1,'best','Bestiary',25,'POW',NULL);
INSERT INTO "skill" VALUES(5,1,'char','Charm',15,'APP',NULL);
INSERT INTO "skill" VALUES(6,1,'cra','Crafting',25,'EDU',1);
INSERT INTO "skill" VALUES(7,1,'det','Detective',15,'INT',NULL);
INSERT INTO "skill" VALUES(8,1,'disg','Disguise',15,'NON',NULL);
INSERT INTO "skill" VALUES(9,1,'dod','Dodge',35,'DEX',NULL);
INSERT INTO "skill" VALUES(10,1,'forg','Forgery',5,'NON',NULL);
INSERT INTO "skill" VALUES(11,1,'geo','Geology',10,'INT',NULL);
INSERT INTO "skill" VALUES(12,1,'intim','Intimidate',15,'SIZ',NULL);
INSERT INTO "skill" VALUES(13,1,'lan','Language',5,'INT',NULL);
INSERT INTO "skill" VALUES(14,1,'lib','Library Use',5,'INT',NULL);
INSERT INTO "skill" VALUES(15,1,'lock','Locksmith',10,'INT',NULL);
INSERT INTO "skill" VALUES(16,1,'myth','Mythology',5,'EDU',NULL);
INSERT INTO "skill" VALUES(17,1,'nav','Navigate',35,'EDU',NULL);
INSERT INTO "skill" VALUES(18,1,'pers','Persuade',20,'APP',NULL);
INSERT INTO "skill" VALUES(19,1,'red','Redstone',20,'INT',NULL);
INSERT INTO "skill" VALUES(20,1,'sci','Science',25,'INT',NULL);
INSERT INTO "skill" VALUES(21,1,'tri','Trickery',10,'DEX',NULL);
INSERT INTO "skill" VALUES(22,1,'ste','Stealth',10,'DEX',NULL);
INSERT INTO "skill" VALUES(23,1,'supp','Support',35,'POW',NULL);
INSERT INTO "skill" VALUES(24,1,'','Axe',25,'STR',NULL);
INSERT INTO "skill" VALUES(25,1,'','Bow',25,'DEX',NULL);
INSERT INTO "skill" VALUES(26,1,'bra','Brawl',20,'SIZ',NULL);
INSERT INTO "skill" VALUES(27,1,'cro','Crossbow',25,'DEX',NULL);
INSERT INTO "skill" VALUES(28,1,'swo','Sword',35,'STR',NULL);
INSERT INTO "skill" VALUES(29,1,'thr','Throw',25,'DEX',NULL);
INSERT INTO "skill" VALUES(30,2,'alch','Alchemy',25,'EDU',NULL);
INSERT INTO "skill" VALUES(31,2,'appr','Appraise',15,'EDU',NULL);
INSERT INTO "skill" VALUES(32,2,'arch','Archaeology',20,'EDU',NULL);
INSERT INTO "skill" VALUES(33,2,'best','Bestiary',25,'POW',NULL);
INSERT INTO "skill" VALUES(34,2,'char','Charm',15,'APP',NULL);
INSERT INTO "skill" VALUES(35,2,'cra','Crafting',25,'EDU',NULL);
INSERT INTO "skill" VALUES(36,2,'det','Detective',15,'INT',NULL);
INSERT INTO "skill" VALUES(37,2,'disg','Disguise',15,'NON',NULL);
INSERT INTO "skill" VALUES(38,2,'dod','Dodge',35,'DEX',NULL);
INSERT INTO "skill" VALUES(39,2,'forg','Forgery',5,'NON',NULL);
INSERT INTO "skill" VALUES(40,2,'geo','Geology',10,'INT',NULL);
INSERT INTO "skill" VALUES(41,2,'intim','Intimidate',15,'SIZ',NULL);
INSERT INTO "skill" VALUES(42,2,'lan','Language',5,'INT',NULL);
INSERT INTO "skill" VALUES(43,2,'lib','Library Use',5,'INT',NULL);
INSERT INTO "skill" VALUES(44,2,'lock','Locksmith',10,'INT',NULL);
INSERT INTO "skill" VALUES(45,2,'myth','Mythology',5,'EDU',NULL);
INSERT INTO "skill" VALUES(46,2,'nav','Navigate',35,'EDU',NULL);
INSERT INTO "skill" VALUES(47,2,'pers','Persuade',20,'APP',NULL);
INSERT INTO "skill" VALUES(48,2,'red','Redstone',20,'INT',NULL);
INSERT INTO "skill" VALUES(49,2,'sci','Science',25,'INT',NULL);
INSERT INTO "skill" VALUES(50,2,'tri','Trickery',10,'DEX',NULL);
INSERT INTO "skill" VALUES(51,2,'ste','Stealth',10,'DEX',NULL);
INSERT INTO "skill" VALUES(52,2,'supp','Support',35,'POW',NULL);
INSERT INTO "skill" VALUES(53,2,'','Axe',25,'STR',NULL);
INSERT INTO "skill" VALUES(54,2,'','Bow',25,'DEX',NULL);
INSERT INTO "skill" VALUES(55,2,'bra','Brawl',20,'SIZ',NULL);
INSERT INTO "skill" VALUES(56,2,'cro','Crossbow',25,'DEX',NULL);
INSERT INTO "skill" VALUES(57,2,'swo','Sword',35,'STR',NULL);
INSERT INTO "skill" VALUES(58,2,'thr','Throw',25,'DEX',NULL);
INSERT INTO "skill" VALUES(59,3,'alch','Alchemy',25,'EDU',NULL);
INSERT INTO "skill" VALUES(60,3,'appr','Appraise',15,'EDU',NULL);
INSERT INTO "skill" VALUES(61,3,'arch','Archaeology',20,'EDU',NULL);
INSERT INTO "skill" VALUES(62,3,'best','Bestiary',25,'POW',NULL);
INSERT INTO "skill" VALUES(63,3,'char','Charm',15,'APP',NULL);
INSERT INTO "skill" VALUES(64,3,'cra','Crafting',25,'EDU',NULL);
INSERT INTO "skill" VALUES(65,3,'det','Detective',15,'INT',NULL);
INSERT INTO "skill" VALUES(66,3,'disg','Disguise',15,'NON',NULL);
INSERT INTO "skill" VALUES(67,3,'dod','Dodge',35,'DEX',NULL);
INSERT INTO "skill" VALUES(68,3,'forg','Forgery',5,'NON',NULL);
INSERT INTO "skill" VALUES(69,3,'geo','Geology',10,'INT',NULL);
INSERT INTO "skill" VALUES(70,3,'intim','Intimidate',15,'SIZ',NULL);
INSERT INTO "skill" VALUES(71,3,'lan','Language',5,'INT',NULL);
INSERT INTO "skill" VALUES(72,3,'lib','Library Use',5,'INT',NULL);
INSERT INTO "skill" VALUES(73,3,'lock','Locksmith',10,'INT',NULL);
INSERT INTO "skill" VALUES(74,3,'myth','Mythology',5,'EDU',NULL);
INSERT INTO "skill" VALUES(75,3,'nav','Navigate',35,'EDU',NULL);
INSERT INTO "skill" VALUES(76,3,'pers','Persuade',20,'APP',NULL);
INSERT INTO "skill" VALUES(77,3,'red','Redstone',20,'INT',NULL);
INSERT INTO "skill" VALUES(78,3,'sci','Science',25,'INT',NULL);
INSERT INTO "skill" VALUES(79,3,'tri','Trickery',10,'DEX',NULL);
INSERT INTO "skill" VALUES(80,3,'ste','Stealth',10,'DEX',NULL);
INSERT INTO "skill" VALUES(81,3,'supp','Support',35,'POW',NULL);
INSERT INTO "skill" VALUES(82,3,'','Axe',25,'STR',NULL);
INSERT INTO "skill" VALUES(83,3,'','Bow',25,'DEX',NULL);
INSERT INTO "skill" VALUES(84,3,'bra','Brawl',20,'SIZ',NULL);
INSERT INTO "skill" VALUES(85,3,'cro','Crossbow',25,'DEX',NULL);
INSERT INTO "skill" VALUES(86,3,'swo','Sword',35,'STR',NULL);
INSERT INTO "skill" VALUES(87,3,'thr','Throw',25,'DEX',NULL);
INSERT INTO "skill" VALUES(88,1,NULL,'Sewing',35,'NON',NULL);
COMMIT;
