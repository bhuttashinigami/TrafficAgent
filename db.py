import sqlite3

def create_database():
    conn = sqlite3.connect('signalData.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS signal_cycles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            cycle_number INTEGER,
            north_current_time INTEGER,
            north_last_time INTEGER,
            south_current_time INTEGER,
            south_last_time INTEGER,
            east_current_time INTEGER,
            east_last_time INTEGER,
            west_current_time INTEGER,
            west_last_time INTEGER,
            current_green_signal TEXT,
            high_traffic_road TEXT,
            north_cars INTEGER,
            south_cars INTEGER,
            east_cars INTEGER,
            west_cars INTEGER
        )
    ''')
    
    conn.commit()
    conn.close()
    print("Database 'signalData.db' created successfully!")

if __name__ == "__main__":
    create_database()