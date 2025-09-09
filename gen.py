import os
import random
import string
import logging
import uuid
import sys
import argparse
from datetime import datetime, timedelta
from faker import Faker
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure, ServerSelectionTimeoutError
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Parse command line arguments
parser = argparse.ArgumentParser(description='Generate customer data for MongoDB Atlas deduplication demo')
parser.add_argument('--drop', action='store_true', help='Drop existing collection without prompt')
parser.add_argument('--append', action='store_true', help='Append to existing collection without prompt')
parser.add_argument('--force', action='store_true', help='Skip all confirmations (same as --drop)')
parser.add_argument('--quiet', action='store_true', help='Reduce logging output')
parser.add_argument('--num-records', type=int, help='Override NUM_RECORDS from .env file')
parser.add_argument('--duplicate-pct', type=float, help='Override DUPLICATE_PERCENTAGE from .env file')
args = parser.parse_args()

# Configure logging
logging_level = logging.WARNING if args.quiet else logging.INFO
logging.basicConfig(
    level=logging_level,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Configuration from environment variables (with command line overrides)
MONGODB_URI = os.getenv('MONGODB_URI')
DB_NAME = os.getenv('DB_NAME', 'dedup_demo')
COLLECTION_NAME = os.getenv('COLLECTION_NAME', 'consumers')

# Allow command line overrides for key parameters
NUM_RECORDS = args.num_records if args.num_records else int(os.getenv('NUM_RECORDS', 21000000))
DUPLICATE_PERCENTAGE = args.duplicate_pct if args.duplicate_pct else float(os.getenv('DUPLICATE_PERCENTAGE', 0.2))

# Validate required environment variables
if not MONGODB_URI:
    logger.error("=" * 80)
    logger.error("❌ MONGODB_URI environment variable is required!")
    logger.error("=" * 80)
    logger.error("Please create a .env file in the project root with the following content:")
    logger.error("")
    logger.error("MONGODB_URI=mongodb+srv://<username>:<password>@<cluster-url>/?retryWrites=true&w=majority")
    logger.error("DB_NAME=dedup_demo")
    logger.error("COLLECTION_NAME=consumers")
    logger.error("NUM_RECORDS=21000000")
    logger.error("DUPLICATE_PERCENTAGE=0.2")
    logger.error("")
    logger.error("Replace <username>, <password>, and <cluster-url> with your actual MongoDB Atlas credentials.")
    logger.error("=" * 80)
    exit(1)

def test_mongodb_connection():
    """Test MongoDB connection and permissions for data generation"""
    try:
        logger.info("🔄 Testing MongoDB connection for data generation...")
        logger.info(f"📊 Database: {DB_NAME}")
        logger.info(f"📁 Collection: {COLLECTION_NAME}")
        logger.info(f"📈 Records to generate: {NUM_RECORDS:,}")
        
        # Create client with extended timeout
        test_client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=15000)
        
        # Test server connection
        server_info = test_client.server_info()
        logger.info(f"✅ Connected to MongoDB Server version: {server_info.get('version', 'unknown')}")
        
        # Test database access
        test_db = test_client[DB_NAME]
        test_collection = test_db[COLLECTION_NAME]
        
        # Test read permission (use fast estimation to avoid hanging on large collections)
        try:
            doc_count = test_collection.estimated_document_count()
            logger.info(f"📄 Collection '{COLLECTION_NAME}' currently contains {doc_count:,} documents")
        except Exception:
            # Fallback: just check if collection exists and has any data
            if test_collection.find_one():
                logger.info(f"📄 Collection '{COLLECTION_NAME}' contains data (exact count skipped for speed)")
            else:
                logger.info(f"📄 Collection '{COLLECTION_NAME}' is empty")
        
        # Test write permission with a small test document
        test_doc = {"_test": True, "timestamp": datetime.now()}
        result = test_collection.insert_one(test_doc)
        logger.info(f"✅ Write test successful. Test document ID: {result.inserted_id}")
        
        # Clean up test document
        test_collection.delete_one({"_id": result.inserted_id})
        logger.info("🧹 Test document cleaned up")
        
        logger.info("🎉 Database connection test successful!")
        return True, test_client, test_db, test_collection
        
    except (ConnectionFailure, ServerSelectionTimeoutError) as e:
        logger.error("=" * 80)
        logger.error("❌ MongoDB Connection Failed!")
        logger.error("=" * 80)
        logger.error(f"Error: {e}")
        logger.error("Possible causes:")
        logger.error("1. Incorrect connection string in MONGODB_URI")
        logger.error("2. Network connectivity issues") 
        logger.error("3. MongoDB Atlas cluster is paused")
        logger.error("4. Invalid username/password")
        logger.error("5. IP address not whitelisted in MongoDB Atlas")
        logger.error("6. Insufficient database permissions for writing")
        logger.error("=" * 80)
        return False, None, None, None
    except Exception as e:
        logger.error(f"❌ Unexpected connection error: {e}")
        return False, None, None, None

# Test connection before proceeding
logger.info("🚀 Starting MongoDB Atlas Deduplication Data Generator")
logger.info("=" * 60)

success, client, db, collection = test_mongodb_connection()

if not success:
    logger.error("💥 Failed to connect to MongoDB. Cannot proceed with data generation.")
    exit(1)

# Initialize Faker
fake = Faker()

# Confirm before dropping collection (use fast method for large collections)
logger.info("🔍 Checking if collection has existing data...")

# Use estimated document count for speed on large collections
try:
    existing_count = collection.estimated_document_count()
    if existing_count == 0:
        # Double-check if any documents exist (very fast)
        existing_count = 1 if collection.find_one() else 0
except Exception as e:
    logger.warning(f"⚠️  Could not estimate document count: {e}")
    # Fallback: check if any documents exist (fast)
    existing_count = 1 if collection.find_one() else 0

if existing_count > 0:
    # Handle based on command line arguments
    if args.force or args.drop:
        logger.info("🗑️  Dropping existing collection (--force/--drop flag)...")
        collection.drop()
        logger.info("✅ Collection dropped successfully")
    elif args.append:
        logger.info("📂 Append mode: Adding new records to existing collection (--append flag)")
        logger.warning(f"⚠️  Warning: This may create additional duplicates!")
    else:
        # Interactive mode
        logger.warning("⚠️  " + "=" * 60)
        if existing_count == 1:
            logger.warning(f"⚠️  Collection '{COLLECTION_NAME}' contains at least 1 document")
        else:
            logger.warning(f"⚠️  Collection '{COLLECTION_NAME}' contains approximately {existing_count:,} documents")
        logger.warning("⚠️  " + "=" * 60)
        logger.info("💡 Options:")
        logger.info("   y = Drop existing data and start fresh")  
        logger.info("   N = Keep existing data and exit (default)")
        logger.info("   a = Add to existing data (append mode)")
        logger.info("-" * 60)
        logger.info("💡 Pro tip: Use --drop, --append, or --force flags to skip this prompt")
        
        response = input("Your choice (y/N/a): ").strip().lower()
        
        if response == 'y':
            logger.info("🗑️  Dropping existing collection...")
            collection.drop()
            logger.info("✅ Collection dropped successfully")
        elif response == 'a':
            logger.info("📂 Append mode: Adding new records to existing collection")
            logger.info(f"⚠️  Warning: This may create additional duplicates!")
            confirm = input("Continue with append mode? (y/N): ").strip().lower()
            if confirm != 'y':
                logger.info("🛑 Cancelled. Exiting.")
                exit(0)
        else:
            logger.info("🛑 Keeping existing collection. Exiting.")
            exit(0)

def generate_object_id():
    """Generate a GUID-like ObjectID similar to the customer format"""
    return uuid.uuid4().hex.upper()

def generate_customer_id():
    """Generate a numeric customer ID"""
    return str(random.randint(10000000, 99999999))

def generate_uuid():
    """Generate a proper UUID"""
    return str(uuid.uuid4()).upper()

def generate_external_id():
    """Generate an external UUID"""
    return str(uuid.uuid4())

def generate_title_info():
    """Generate title code and text"""
    titles = [
        ("Z001", "Mr"),
        ("Z002", "Mrs"),
        ("Z011", "Miss"),
        ("Z003", "Dr"),
        ("Z004", "Prof"),
        ("Z005", "Ms")
    ]
    return random.choice(titles)

def generate_gender_info():
    """Generate gender code and text"""
    genders = [
        ("1", "Male"),
        ("2", "Female"),
        ("3", "Other")
    ]
    return random.choice(genders)

def generate_language_info():
    """Generate language code and text"""
    languages = [
        ("EN", "English"),
        ("ES", "Spanish"),
        ("FR", "French"),
        ("DE", "German"),
        ("IT", "Italian")
    ]
    return random.choice(languages)

def normalize_phone(phone):
    """Normalize phone number by removing spaces and formatting"""
    digits_only = ''.join(filter(str.isdigit, phone))
    if len(digits_only) >= 10:
        # Add country code if not present
        if not phone.startswith('+'):
            return '+1' + digits_only[-10:]
        else:
            return '+' + digits_only
    return '+' + digits_only

def introduce_typo(text, num_typos=1):
    """
    Introduce realistic typos into text including:
    - Character substitution
    - Character deletion
    - Character insertion
    - Character transposition
    """
    if not text or len(text) < 2:
        return text
        
    text = list(text)
    operations = ['substitute', 'delete', 'insert', 'transpose']
    
    for _ in range(num_typos):
        if len(text) < 2:
            break
            
        operation = random.choice(operations)
        idx = random.randint(0, len(text) - 1)
        
        if operation == 'substitute':
            # Replace with similar character (keyboard adjacent or phonetically similar)
            original_char = text[idx].lower()
            keyboard_adjacent = {
                'a': 'sq', 'b': 'vgn', 'c': 'xvf', 'd': 'sfre', 'e': 'wrd',
                'f': 'dgrt', 'g': 'fhty', 'h': 'gyuj', 'i': 'uko', 'j': 'hnik',
                'k': 'jmlo', 'l': 'kpo', 'm': 'njk', 'n': 'bmhj', 'o': 'ilp',
                'p': 'ol', 'q': 'wa', 'r': 'etd', 's': 'awedx', 't': 'rfgy',
                'u': 'yhi', 'v': 'cfgb', 'w': 'qase', 'x': 'zsdc', 'y': 'tghu',
                'z': 'asx'
            }
            if original_char in keyboard_adjacent:
                text[idx] = random.choice(keyboard_adjacent[original_char])
            else:
                text[idx] = random.choice(string.ascii_lowercase)
                
        elif operation == 'delete' and len(text) > 1:
            text.pop(idx)
            
        elif operation == 'insert':
            text.insert(idx, random.choice(string.ascii_lowercase))
            
        elif operation == 'transpose' and len(text) > 1 and idx < len(text) - 1:
            text[idx], text[idx + 1] = text[idx + 1], text[idx]
    
    return ''.join(text)

def generate_customer_record():
    """Generate a complete customer record matching the provided structure"""
    object_id = generate_object_id()
    customer_id = generate_customer_id()
    customer_uuid = generate_uuid()
    external_id = generate_external_id()
    
    # Personal info
    title_code, title_text = generate_title_info()
    first_name = fake.first_name()
    middle_name = fake.first_name()[0] if random.random() > 0.5 else ""
    last_name = fake.last_name()
    gender_code, gender_text = generate_gender_info()
    lang_code, lang_text = generate_language_info()
    
    # Contact info
    raw_phone = fake.phone_number()
    normalized_phone = normalize_phone(raw_phone)
    raw_mobile = fake.phone_number()
    normalized_mobile = normalize_phone(raw_mobile)
    
    # Email - create custom format similar to sample
    email_prefix = f"{first_name.lower()}{random.randint(1, 999)}.{last_name.lower()}{random.randint(1000, 9999)}"
    email = f"{email_prefix}@yopmail.com"
    
    # Address info
    street_address = fake.street_address()
    city = fake.city()
    state_abbrev = fake.state_abbr()
    state_name = fake.state()
    postal_code = fake.zipcode()
    country_code = random.choice(["US", "CA", "UK", "DE", "FR"])
    country_name = {"US": "United States", "CA": "Canada", "UK": "United Kingdom", 
                   "DE": "Germany", "FR": "France"}[country_code]
    
    # Formatted names and addresses
    formatted_name = f"{first_name}"
    if middle_name:
        formatted_name += f" {middle_name}"
    formatted_name += f" {last_name}"
    
    formatted_address = f"{street_address} / {city} {state_abbrev} {postal_code} / {country_code}"
    
    # Dates
    creation_date = fake.date_time_between(start_date='-2y', end_date='now')
    changed_date = fake.date_time_between(start_date=creation_date, end_date='now')
    
    # Create the main customer record
    record = {
        "ObjectID": object_id,
        "CustomerID": customer_id,
        "UUID": customer_uuid,
        "ExternalID": external_id,
        "ExternalSystem": "YCOMM",
        "RoleCode": "CRM000",
        "RoleCodeText": "Customer",
        "LifeCycleStatusCode": random.choice(["1", "2", "3"]),
        "LifeCycleStatusCodeText": random.choice(["Inactive", "Active", "Prospect"]),
        "TitleCode": title_code,
        "TitleCodeText": title_text,
        "FirstName": first_name,
        "MiddleName": middle_name,
        "LastName": last_name,
        "GenderCode": gender_code,
        "GenderCodeText": gender_text,
        "LanguageCode": lang_code,
        "LanguageCodeText": lang_text,
        "FormattedName": formatted_name,
        "FormattedPostalAddressDescription": formatted_address,
        "CountryCode": country_code,
        "CountryCodeText": country_name,
        "StateCode": state_abbrev,
        "StateCodeText": state_name,
        "AddressLine1": f"Address_Line_1_{random.randint(1000, 9999)}",
        "AddressLine2": f"Address_Line_2_{random.randint(1000, 9999)}",
        "Street": street_address,
        "AddressLine4": f"Address_Line_4_{random.randint(1000, 9999)}",
        "AddressLine5": f"Address_Line_5_{random.randint(1000, 9999)}",
        "City": city,
        "StreetPostalCode": postal_code,
        "County": f"County {random.randint(1000, 9999)}",
        "POBoxIndicator": random.choice([True, False]),
        "TimeZoneCode": random.choice(["PST", "EST", "MST", "CST"]),
        "TimeZoneCodeText": random.choice([
            "(UTC-08:00) Pacific Time (Los Angeles, Tijuana, Yukon)",
            "(UTC-05:00) Eastern Time (New York, Toronto)",
            "(UTC-07:00) Mountain Time (Denver, Calgary)",
            "(UTC-06:00) Central Time (Chicago, Mexico City)"
        ]),
        "Phone": raw_phone,
        "NormalisedPhone": normalized_phone,
        "Mobile": raw_mobile,
        "NormalisedMobile": normalized_mobile,
        "Email": email,
        "EmailInvalidIndicator": False,
        "SalesSupportBlockingIndicator": False,
        "CreationOn": creation_date,
        "CreatedBy": random.choice(["ODL Data", "System Import", "Manual Entry"]),
        "CreatedByIdentityUUID": str(uuid.uuid4()).upper(),
        "ChangedOn": changed_date,
        "ChangedBy": fake.name(),
        "ChangedByIdentityUUID": str(uuid.uuid4()).upper(),
        "EntityLastChangedOn": changed_date,
        "ETag": changed_date,
        # Random boolean flags
        "LX_INC_DG": random.choice([True, False]),
        "LX_INC_EM": random.choice([True, False]),
        "LX_INC_IA_KUT": random.choice([True, False]),
        "LX_INC_IL_KUT": random.choice([True, False]),
        "LX_INC_IR_KUT": random.choice([True, False]),
        "LX_INC_IV_KUT": random.choice([True, False]),
        "LX_INC_PCOMM_KUT": random.choice([True, False]),
        "LX_INC_SO": str(random.randint(100, 999)),
        "LX_INC_SOText": random.choice(["Migration", "Import", "Manual", "API"]),
        "LX_LEGA_ID": f"CA_{datetime.now().strftime('%Y%m%d%H%M%S')}",
        
        # Individual Customer Address array
        "IndividualCustomerAddress": [
            {
                "ObjectID": generate_object_id(),
                "ParentObjectID": object_id,
                "CustomerID": customer_id,
                "MainIndicator": True,
                "ShipTo": True,
                "DefaultShipTo": True,
                "BillTo": True,
                "DefaultBillTo": True,
                "FormattedPostalAddressDescription": formatted_address,
                "FormattedAddressFirstLineDescription": formatted_name,
                "FormattedAddressSecondLineDescription": street_address,
                "FormattedAddressThirdLineDescription": f"{city} {state_abbrev}  {postal_code}",
                "FormattedAddressFourthLineDescription": country_name,
                "FormattedPostalAddressFirstLineDescription": street_address,
                "FormattedPostalAddressSecondLineDescription": f"{city} {state_abbrev}  {postal_code}",
                "FormattedPostalAddressThirdLineDescription": country_name,
                "CountryCode": country_code,
                "CountryCodeText": country_name,
                "StateCode": state_abbrev,
                "StateCodeText": state_name,
                "AddressLine1": f"Address_Line_1_{random.randint(1000, 9999)}",
                "AddressLine2": f"Address_Line_2_{random.randint(1000, 9999)}",
                "Street": street_address,
                "AddressLine4": f"Address_Line_4_{random.randint(1000, 9999)}",
                "AddressLine5": f"Address_Line_5_{random.randint(1000, 9999)}",
                "City": city,
                "StreetPostalCode": postal_code,
                "County": f"County {random.randint(1000, 9999)}",
                "POBoxIndicator": False,
                "TimeZoneCode": random.choice(["PST", "EST", "MST", "CST"]),
                "TimeZoneCodeText": random.choice([
                    "(UTC-08:00) Pacific Time (Los Angeles, Tijuana, Yukon)",
                    "(UTC-05:00) Eastern Time (New York, Toronto)",
                    "(UTC-07:00) Mountain Time (Denver, Calgary)",
                    "(UTC-06:00) Central Time (Chicago, Mexico City)"
                ]),
                "Latitude": "0.00000000000000",
                "Longitude": "0.00000000000000",
                "Phone": raw_phone,
                "NormalisedPhone": normalized_phone,
                "Mobile": raw_mobile,
                "NormalisedMobile": normalized_mobile,
                "Email": email,
                "EmailInvalidIndicator": False,
                "ETag": changed_date
            }
        ],
        "IndividualCustomerTaxNumber": []
    }
    
    return record

def validate_record(record):
    """Validate that a record has all required fields"""
    required_fields = ['FirstName', 'LastName', 'Email', 'NormalisedPhone', 'FormattedPostalAddressDescription']
    return all(field in record and record[field] for field in required_fields)

def create_duplicates_from_original(original_record):
    """Create a duplicate record with typos from an original record"""
    duplicate = original_record.copy()
    
    # Remove MongoDB's _id field to ensure uniqueness for the duplicate
    if '_id' in duplicate:
        del duplicate['_id']
    
    # Create new unique IDs for the duplicate
    duplicate["ObjectID"] = generate_object_id()
    duplicate["CustomerID"] = generate_customer_id()
    duplicate["UUID"] = generate_uuid()
    duplicate["ExternalID"] = generate_external_id()
    
    # Update nested address with new IDs
    if "IndividualCustomerAddress" in duplicate and duplicate["IndividualCustomerAddress"]:
        # Remove any _id field from nested address objects
        if '_id' in duplicate["IndividualCustomerAddress"][0]:
            del duplicate["IndividualCustomerAddress"][0]['_id']
        duplicate["IndividualCustomerAddress"][0]["ObjectID"] = generate_object_id()
        duplicate["IndividualCustomerAddress"][0]["ParentObjectID"] = duplicate["ObjectID"]
        duplicate["IndividualCustomerAddress"][0]["CustomerID"] = duplicate["CustomerID"]
    
    # Introduce typos with varying intensity
    typo_intensity = random.choice([1, 1, 1, 2])  # More likely to have 1 typo
    
    duplicate["FirstName"] = introduce_typo(duplicate["FirstName"], random.randint(1, typo_intensity))
    duplicate["LastName"] = introduce_typo(duplicate["LastName"], random.randint(1, typo_intensity))
    duplicate["Email"] = introduce_typo(duplicate["Email"], 1)  # Be more conservative with emails
    
    # Update the formatted name with typos
    formatted_name = f"{duplicate['FirstName']}"
    if duplicate.get("MiddleName"):
        formatted_name += f" {duplicate['MiddleName']}"
    formatted_name += f" {duplicate['LastName']}"
    duplicate["FormattedName"] = formatted_name
    
    # Sometimes introduce phone typos
    if random.random() < 0.7:
        duplicate["Phone"] = introduce_typo(duplicate["Phone"], 1)
        duplicate["NormalisedPhone"] = normalize_phone(duplicate["Phone"])
        duplicate["Mobile"] = introduce_typo(duplicate["Mobile"], 1)
        duplicate["NormalisedMobile"] = normalize_phone(duplicate["Mobile"])
        
        # Update nested address phone info too
        if "IndividualCustomerAddress" in duplicate and duplicate["IndividualCustomerAddress"]:
            duplicate["IndividualCustomerAddress"][0]["Phone"] = duplicate["Phone"]
            duplicate["IndividualCustomerAddress"][0]["NormalisedPhone"] = duplicate["NormalisedPhone"]
            duplicate["IndividualCustomerAddress"][0]["Mobile"] = duplicate["Mobile"]
            duplicate["IndividualCustomerAddress"][0]["NormalisedMobile"] = duplicate["NormalisedMobile"]
            duplicate["IndividualCustomerAddress"][0]["Email"] = duplicate["Email"]
            duplicate["IndividualCustomerAddress"][0]["FormattedAddressFirstLineDescription"] = formatted_name
    
    duplicate["record_type"] = "duplicate"
    duplicate["original_customer_id"] = original_record.get("CustomerID", "unknown")
    
    return duplicate

# Calculate batch-based generation strategy
logger.info(f"🚀 Generating {NUM_RECORDS:,} records with {DUPLICATE_PERCENTAGE*100:.1f}% duplicates")
logger.info("📊 Using memory-efficient batch processing approach")

num_originals = int(NUM_RECORDS * (1 - DUPLICATE_PERCENTAGE))
num_duplicates = int(NUM_RECORDS * DUPLICATE_PERCENTAGE)
batch_size = 8000  # Process in batches to manage memory usage

logger.info(f"📝 Plan: {num_originals:,} originals + {num_duplicates:,} duplicates = {NUM_RECORDS:,} total")
logger.info(f"🔄 Batch size: {batch_size:,} records per batch")

# Track statistics
total_inserted = 0
original_count = 0
duplicate_count = 0
reference_originals = []  # Keep a sample of originals for duplicate generation

try:
    # PHASE 1: Generate and insert original records in batches
    logger.info("=" * 60)
    logger.info("📋 PHASE 1: Generating Original Records")
    logger.info("=" * 60)
    
    for batch_start in range(0, num_originals, batch_size):
        batch_end = min(batch_start + batch_size, num_originals)
        current_batch_size = batch_end - batch_start
        
        logger.info(f"🔄 Generating original batch {batch_start//batch_size + 1:,} ({current_batch_size:,} records)")
        
        # Generate batch of original records
        batch_records = []
        for i in range(current_batch_size):
            record = generate_customer_record()
            record["record_type"] = "original"
            
            if validate_record(record):
                batch_records.append(record)
                
                # Keep a sample for duplicate generation (every 100th record)
                if len(reference_originals) < 50000 and random.random() < 0.1:
                    reference_originals.append(record)
            else:
                logger.warning(f"Invalid record generated at index {batch_start + i}")
        
        # Insert batch
        if batch_records:
            collection.insert_many(batch_records)
            original_count += len(batch_records)
            total_inserted += len(batch_records)
            
            logger.info(f"✅ Inserted {len(batch_records):,} original records. "
                       f"Total progress: {total_inserted:,}/{NUM_RECORDS:,} "
                       f"({total_inserted/NUM_RECORDS*100:.1f}%)")
    
    logger.info(f"✅ Phase 1 complete! Inserted {original_count:,} original records")
    logger.info(f"📚 Collected {len(reference_originals):,} reference records for duplicate generation")
    
    # PHASE 2: Generate and insert duplicate records in batches
    if num_duplicates > 0 and reference_originals:
        logger.info("=" * 60)
        logger.info("📋 PHASE 2: Generating Duplicate Records")
        logger.info("=" * 60)
        
        for batch_start in range(0, num_duplicates, batch_size):
            batch_end = min(batch_start + batch_size, num_duplicates)
            current_batch_size = batch_end - batch_start
            
            logger.info(f"🔄 Generating duplicate batch {batch_start//batch_size + 1:,} ({current_batch_size:,} records)")
            
            # Generate batch of duplicate records
            batch_records = []
            for i in range(current_batch_size):
                # Pick a random original as base for duplicate
                base_original = random.choice(reference_originals)
                duplicate = create_duplicates_from_original(base_original)
                batch_records.append(duplicate)
            
            # Insert batch
            collection.insert_many(batch_records)
            duplicate_count += len(batch_records)
            total_inserted += len(batch_records)
            
            logger.info(f"✅ Inserted {len(batch_records):,} duplicate records. "
                       f"Total progress: {total_inserted:,}/{NUM_RECORDS:,} "
                       f"({total_inserted/NUM_RECORDS*100:.1f}%)")
        
        logger.info(f"✅ Phase 2 complete! Inserted {duplicate_count:,} duplicate records")
    
    # PHASE 3: Create indexes for optimal search performance
    logger.info("=" * 60)
    logger.info("📋 PHASE 3: Creating Database Indexes")
    logger.info("=" * 60)
    
    logger.info("🔍 Creating search indexes...")
    collection.create_index([("FirstName", "text"), ("LastName", "text"), ("Email", "text")])
    collection.create_index("CustomerID")
    collection.create_index("Email")
    collection.create_index([("FirstName", 1), ("LastName", 1)])
    collection.create_index([("NormalisedPhone", 1)])
    collection.create_index([("NormalisedMobile", 1)])
    collection.create_index("record_type")  # For filtering originals vs duplicates
    
    # Final statistics
    logger.info("=" * 60)
    logger.info("🎉 DATA GENERATION COMPLETE!")
    logger.info("=" * 60)
    logger.info(f"✅ Successfully inserted {total_inserted:,} customer records")
    logger.info(f"   📊 Original records: {original_count:,}")
    logger.info(f"   📊 Duplicate records: {duplicate_count:,}")
    logger.info(f"   📊 Duplicate percentage: {duplicate_count/total_inserted*100:.1f}%")
    logger.info(f"   📊 Total collection size: {total_inserted:,} records")
    logger.info(f"   🎯 Target achieved: {total_inserted == NUM_RECORDS}")
    
    # Verify final count (use fast estimation for large collections)
    logger.info("🔍 Verifying final collection size...")
    try:
        final_count = collection.estimated_document_count()
        logger.info(f"🔍 Database verification: approximately {final_count:,} documents in collection")
        
        if abs(final_count - total_inserted) > total_inserted * 0.05:  # Allow 5% variance for estimation
            logger.warning(f"⚠️  Count estimate variance! Expected {total_inserted:,}, estimated {final_count:,}")
    except Exception as e:
        logger.warning(f"⚠️  Could not verify final count: {e}")

except Exception as e:
    logger.error(f"❌ Failed during batch processing: {e}")
    logger.error(f"📊 Progress before failure: {total_inserted:,}/{NUM_RECORDS:,} records inserted")
    exit(1)
finally:
    client.close()
    logger.info("Database connection closed")