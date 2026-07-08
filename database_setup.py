import sqlite3

def initialize_db():
    # This creates a file called cloudnova.db in your folder
    conn = sqlite3.connect('cloudnova.db')
    cursor = conn.cursor()

    # 1. Create Employees Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Employees (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            role TEXT NOT NULL
        )
    ''')

    # 2. Create Tasks Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS Tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            description TEXT NOT NULL,
            assignee_id INTEGER,
            status TEXT NOT NULL,
            priority TEXT NOT NULL,
            FOREIGN KEY(assignee_id) REFERENCES Employees(id)
        )
    ''')

    # Insert Dummy Data (Only if the table is empty)
    cursor.execute("SELECT COUNT(*) FROM Employees")
    if cursor.fetchone()[0] == 0:
        cursor.executemany('INSERT INTO Employees (id, name, role) VALUES (?, ?, ?)', [
            (1, 'Salil', 'Architect'),
            (2, 'Sara', 'DevOps Engineer')
        ])
        cursor.executemany('INSERT INTO Tasks (description, assignee_id, status, priority) VALUES (?, ?, ?, ?)', [
            ('Setup Cloud Infrastructure', 1, 'In-Progress', 'High'),
            ('Configure Firewall', 2, 'Pending', 'Critical')
        ])

    conn.commit()
    conn.close()
    print("Database initialized successfully!")

if __name__ == "__main__":
    initialize_db()

























