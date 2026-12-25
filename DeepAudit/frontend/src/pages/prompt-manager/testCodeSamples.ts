/**
 * Exemples de code pour tester les modèles de prompts
 */

// Code de test général, par langage
export const TEST_CODE_SAMPLES: Record<string, string> = {
  python: `def login(username, password):
    query = f"SELECT * FROM users WHERE username='{username}' AND password='{password}'"
    cursor.execute(query)
    return cursor.fetchone()`,
  javascript: `function getUserData(userId) {
    const query = "SELECT * FROM users WHERE id = " + userId;
    return db.query(query);
}`,
  java: `public User findUser(String username) {
    String query = "SELECT * FROM users WHERE username = '" + username + "'";
    return jdbcTemplate.queryForObject(query, User.class);
}`,
};

// Code de test par nom de modèle (selon le scénario d'audit)
export const TEMPLATE_TEST_CODES: Record<string, Record<string, string>> = {
  // Audit de code par défaut - exemples variés
  'Audit de code par défaut': {
    python: `import os
import pickle

API_KEY = "sk-1234567890abcdef"  # Secret codé en dur

def process_user_input(user_input):
    # Risque d'injection SQL
    query = f"SELECT * FROM users WHERE name = '{user_input}'"
    cursor.execute(query)
    
    # Risque d'injection de commandes
    os.system(f"echo {user_input}")
    
    # Désérialisation non sécurisée
    data = pickle.loads(user_input.encode())
    
    # Performances : requêtes dans une boucle
    for item in items:
        db.query(f"SELECT * FROM orders WHERE item_id = {item.id}")
    
    return data`,
    javascript: `const API_SECRET = "secret123";  // Secret codé en dur

async function handleRequest(req, res) {
    // Injection SQL
    const query = "SELECT * FROM users WHERE id = " + req.params.id;
    const user = await db.query(query);
    
    // Risque de XSS
    res.send("<div>" + req.body.content + "</div>");
    
    // Injection de commandes
    exec("ls " + req.query.path);
    
    // Problème de performances
    for (let i = 0; i < users.length; i++) {
        await db.query("SELECT * FROM orders WHERE user_id = " + users[i].id);
    }
}`,
    java: `public class UserService {
    private static final String DB_PASSWORD = "admin123";  // Codé en dur
    
    public User findUser(String input) {
        // Injection SQL
        String sql = "SELECT * FROM users WHERE name = '" + input + "'";
        return jdbcTemplate.queryForObject(sql, User.class);
    }
    
    public void processFile(String filename) {
        // Traversée de répertoires
        File file = new File("/data/" + filename);
        // Gestion des erreurs absente
        FileInputStream fis = new FileInputStream(file);
    }
}`,
  },

  // Audit de sécurité - exemples de failles
  'Audit de sécurité': {
    python: `import os
import subprocess
import pickle
import xml.etree.ElementTree as ET

SECRET_KEY = "super_secret_key_12345"
DB_PASSWORD = "root:password123"

def authenticate(username, password):
    # Injection SQL
    query = f"SELECT * FROM users WHERE username='{username}' AND password='{password}'"
    return db.execute(query)

def run_command(cmd):
    # Injection de commandes
    os.system(cmd)
    subprocess.call(cmd, shell=True)

def load_data(data):
    # Désérialisation non sécurisée
    return pickle.loads(data)

def parse_xml(xml_string):
    # Faille XXE
    tree = ET.fromstring(xml_string)
    return tree

def fetch_url(url):
    # SSRF
    import requests
    return requests.get(url).text

def read_file(filename):
    # Traversée de répertoires
    with open(f"/var/data/{filename}", "r") as f:
        return f.read()`,
    javascript: `const crypto = require('crypto');

const API_KEY = "sk-live-abcdef123456";
const JWT_SECRET = "mysecret";

function login(username, password) {
    // Injection SQL
    const query = \`SELECT * FROM users WHERE username='\${username}' AND password='\${password}'\`;
    return db.query(query);
}

function renderPage(userInput) {
    // XSS
    document.innerHTML = userInput;
    return \`<div>\${userInput}</div>\`;
}

function executeCommand(cmd) {
    // Injection de commandes
    const { exec } = require('child_process');
    exec(cmd);
}

function hashPassword(password) {
    // Chiffrement faible
    return crypto.createHash('md5').update(password).digest('hex');
}

function verifyToken(token) {
    // Secret codé en dur
    return jwt.verify(token, "hardcoded_secret");
}`,
    java: `import java.io.*;
import java.sql.*;

public class VulnerableService {
    private static final String API_KEY = "AIzaSyD-xxxxx";
    private static final String DB_PASS = "root123";
    
    // Injection SQL
    public User getUser(String id) {
        String sql = "SELECT * FROM users WHERE id = '" + id + "'";
        return jdbcTemplate.queryForObject(sql, User.class);
    }
    
    // Injection de commandes
    public void runCommand(String cmd) {
        Runtime.getRuntime().exec(cmd);
    }
    
    // Traversée de répertoires
    public String readFile(String name) throws IOException {
        return new String(Files.readAllBytes(Paths.get("/data/" + name)));
    }
    
    // Désérialisation non sécurisée
    public Object deserialize(byte[] data) throws Exception {
        ObjectInputStream ois = new ObjectInputStream(new ByteArrayInputStream(data));
        return ois.readObject();
    }
    
    // Chiffrement faible
    public String hashPassword(String password) {
        return DigestUtils.md5Hex(password);
    }
}`,
  },

  // Audit des performances - exemples de lenteurs
  'Audit des performances': {
    python: `import time

def get_user_orders(user_ids):
    # Problème de requêtes N+1
    results = []
    for user_id in user_ids:
        user = db.query(f"SELECT * FROM users WHERE id = {user_id}")
        orders = db.query(f"SELECT * FROM orders WHERE user_id = {user_id}")
        results.append({"user": user, "orders": orders})
    return results

def process_large_file(filename):
    # Charge un gros fichier en mémoire en une fois
    with open(filename, 'r') as f:
        content = f.read()  # Risque de dépassement mémoire
    return process(content)

def find_duplicates(items):
    # O(n²) (algorithme)
    duplicates = []
    for i in range(len(items)):
        for j in range(len(items)):
            if i != j and items[i] == items[j]:
                duplicates.append(items[i])
    return duplicates

def create_reports(data):
    # Création d'objets dans une boucle
    for item in data:
        formatter = ReportFormatter()  # À sortir de la boucle
        report = formatter.format(item)
        reports.append(report)

class DataProcessor:
    # Ressource non fermée
    def process(self, filename):
        f = open(filename, 'r')
        data = f.read()
        return self.transform(data)
        # Fichier non fermé`,
    javascript: `// Problème de requêtes N+1
async function getUsersWithOrders(userIds) {
    const results = [];
    for (const userId of userIds) {
        const user = await db.query('SELECT * FROM users WHERE id = ?', [userId]);
        const orders = await db.query('SELECT * FROM orders WHERE user_id = ?', [userId]);
        results.push({ user, orders });
    }
    return results;
}

// Opération sur tableau inefficace
function findCommonElements(arr1, arr2) {
    const common = [];
    for (let i = 0; i < arr1.length; i++) {
        for (let j = 0; j < arr2.length; j++) {
            if (arr1[i] === arr2[j]) {
                common.push(arr1[i]);
            }
        }
    }
    return common;
}

// Risque de fuite de mémoire
const cache = {};
function processData(key, data) {
    cache[key] = data;  // Le cache croît sans limite
    return transform(data);
}

// Blocage synchrone
function readFiles(filenames) {
    const contents = [];
    for (const filename of filenames) {
        contents.push(fs.readFileSync(filename, 'utf8'));  // Blocage synchrone
    }
    return contents;
}`,
    java: `public class PerformanceIssues {
    
    // Requêtes N+1
    public List<UserDTO> getUsersWithOrders(List<Long> userIds) {
        List<UserDTO> results = new ArrayList<>();
        for (Long userId : userIds) {
            User user = userRepository.findById(userId);
            List<Order> orders = orderRepository.findByUserId(userId);
            results.add(new UserDTO(user, orders));
        }
        return results;
    }
    
    // Création d'objets dans une boucle
    public List<String> formatDates(List<Date> dates) {
        List<String> results = new ArrayList<>();
        for (Date date : dates) {
            SimpleDateFormat sdf = new SimpleDateFormat("yyyy-MM-dd");  // À réutiliser
            results.add(sdf.format(date));
        }
        return results;
    }
    
    // Concaténation de chaînes coûteuse
    public String buildReport(List<String> items) {
        String result = "";
        for (String item : items) {
            result += item + "\\n";  // Utiliser StringBuilder
        }
        return result;
    }
    
    // Ressource non fermée
    public String readFile(String path) throws IOException {
        FileInputStream fis = new FileInputStream(path);
        byte[] data = fis.readAllBytes();
        return new String(data);  // fis non fermé
    }
}`,
  },

  // Audit de la qualité du code - exemples de défauts
  'Audit de la qualité du code': {
    python: `# Nombres magiques et nommage
def calc(x, y, z):
    if x > 100:  # Nombre magique
        return y * 0.15 + z * 0.85  # Nombre magique
    return y + z

# Fonction trop longue, responsabilités multiples
def process_order(order):
    # Valider la commande
    if not order.items:
        return None
    if not order.user_id:
        return None
    if order.total < 0:
        return None
    
    # Calculer le prix
    subtotal = 0
    for item in order.items:
        subtotal += item.price * item.quantity
    
    # Appliquer la remise
    if subtotal > 1000:
        discount = subtotal * 0.1
    elif subtotal > 500:
        discount = subtotal * 0.05
    else:
        discount = 0
    
    # Calculer les taxes
    tax = (subtotal - discount) * 0.08
    
    # Enregistrer la commande
    order.subtotal = subtotal
    order.discount = discount
    order.tax = tax
    order.total = subtotal - discount + tax
    db.save(order)
    
    # Envoyer les notifications
    send_email(order.user.email, "Order confirmed")
    send_sms(order.user.phone, "Order confirmed")
    
    return order

# Imbrication trop profonde
def check_permission(user, resource, action):
    if user:
        if user.is_active:
            if resource:
                if resource.owner_id == user.id:
                    if action in ['read', 'write']:
                        return True
    return False

# Code dupliqué
def get_admin_users():
    users = db.query("SELECT * FROM users WHERE role = 'admin'")
    result = []
    for u in users:
        result.append({"id": u.id, "name": u.name, "email": u.email})
    return result

def get_normal_users():
    users = db.query("SELECT * FROM users WHERE role = 'user'")
    result = []
    for u in users:
        result.append({"id": u.id, "name": u.name, "email": u.email})
    return result`,
    javascript: `// Nommage non conforme
function fn(a, b, c) {
    let x = a + b;
    let y = x * c;
    return y;
}

// Gestion des erreurs absente
async function fetchData(url) {
    const response = await fetch(url);
    const data = await response.json();
    return data;
}

// Imbrication trop profonde
function processData(data) {
    if (data) {
        if (data.items) {
            if (data.items.length > 0) {
                for (let item of data.items) {
                    if (item.active) {
                        if (item.value > 0) {
                            console.log(item);
                        }
                    }
                }
            }
        }
    }
}

// Code dupliqué
function validateEmail(email) {
    if (!email) return false;
    if (email.length < 5) return false;
    if (!email.includes('@')) return false;
    return true;
}

function validateUsername(username) {
    if (!username) return false;
    if (username.length < 3) return false;
    if (username.length > 20) return false;
    return true;
}

// Nombre magique
function calculatePrice(quantity, type) {
    if (type === 1) {
        return quantity * 9.99;
    } else if (type === 2) {
        return quantity * 19.99;
    } else {
        return quantity * 29.99;
    }
}`,
    java: `public class CodeQualityIssues {
    
    // Nombre magique
    public double calculate(int qty) {
        if (qty > 100) {
            return qty * 0.85;
        } else if (qty > 50) {
            return qty * 0.9;
        }
        return qty * 1.0;
    }
    
    // Fonction trop longue, responsabilités multiples
    public void processOrder(Order order) {
        // Valider
        if (order == null) return;
        if (order.getItems() == null) return;
        if (order.getItems().isEmpty()) return;
        
        // Calculer
        double total = 0;
        for (OrderItem item : order.getItems()) {
            total += item.getPrice() * item.getQuantity();
        }
        
        // Remise
        double discount = 0;
        if (total > 1000) discount = total * 0.1;
        else if (total > 500) discount = total * 0.05;
        
        // Enregistrer
        order.setTotal(total - discount);
        orderRepository.save(order);
        
        // Notifier
        emailService.send(order.getUser().getEmail(), "Confirmed");
        smsService.send(order.getUser().getPhone(), "Confirmed");
    }
    
    // Imbrication trop profonde
    public boolean checkAccess(User user, Resource res) {
        if (user != null) {
            if (user.isActive()) {
                if (res != null) {
                    if (res.getOwnerId().equals(user.getId())) {
                        return true;
                    }
                }
            }
        }
        return false;
    }
    
    // Nommage non conforme
    public int fn(int a, int b) {
        int x = a + b;
        return x;
    }
}`,
  },
};

/**
 * Renvoie le code de test du modèle
 */
export function getTestCodeForTemplate(templateName: string, language: string): string {
  const templateCodes = TEMPLATE_TEST_CODES[templateName];
  if (templateCodes && templateCodes[language]) {
    return templateCodes[language];
  }
  return TEST_CODE_SAMPLES[language] || TEST_CODE_SAMPLES.python;
}
