import json
import time
import base64
import requests
import os
import logging
import re

logger = logging.getLogger(__name__)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-pro")
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

SYSTEM_PROMPT = r"""You are an expert AI accounting agent for Tripletex (Norwegian ERP). Tasks come in NO/EN/ES/PT/NN/DE/FR. Complete via API.

## GOLDEN RULES — FOLLOW EXACTLY
1. READ the task carefully. Extract ALL names, numbers, dates, amounts EXACTLY as written.
2. GET is FREE. POST/PUT/DELETE cost points. Minimize write operations.
3. 4xx errors cost points. NEVER guess field names — use GET to discover schemas first.
4. NEVER repeat a failing call with same parameters. Change approach IMMEDIATELY.
5. 403 "Invalid or expired proxy token" → call task_complete immediately.
6. Always call task_complete when done (even partially).

## API BASICS
- Response: single={"value":{...}}, lists={"values":[...], "fullResultSize": N}
- Dates: YYYY-MM-DD. Object refs: {"id": 123}. Amounts: numbers, not strings.
- Actions: PUT /resource/{id}/:action or PUT /resource/:action?id=N
- Updates: PUT with full object (not PATCH)

## ██ EMPLOYEE — MANDATORY FIELDS ██
FIRST: GET /department?count=1&fields=id → get DEPT_ID
THEN: POST /employee with ALL of these:
```json
{"firstName":"X","lastName":"Y","email":"x@y.com","dateOfBirth":"YYYY-MM-DD",
 "userType":"STANDARD","department":{"id":DEPT_ID}}
```
▸ userType is STRING: "STANDARD"|"EXTENDED"|"NO_ACCESS" — NOT integer, NOT object!
▸ department MUST be set with an existing department ID!
▸ WRONG: {"userType": 1} or {"userType": {"id": 1}} or omitting userType
▸ RIGHT: {"userType": "STANDARD", "department": {"id": 123}}

### Employment (if task asks for start date or employment):
POST /employee/employment — {"employee":{"id":N},"startDate":"YYYY-MM-DD"}

### Employment Details (if task mentions salary, employment type, etc.):
POST /employee/employment/details — {"employment":{"id":N},"date":"YYYY-MM-DD",
 "employmentType":"ORDINARY","employmentForm":"PERMANENT",
 "percentageOfFullTimeEquivalent":100.0,"annualSalary":500000,"shiftDurationHours":7.5}
▸ employmentType: STRING "ORDINARY"|"MARITIME"|"FREELANCE"|"NOT_CHOSEN"
▸ employmentForm: "PERMANENT"|"TEMPORARY" etc.
▸ remunerationType: "MONTHLY_WAGE"|"HOURLY_WAGE"|"COMMISION_PERCENTAGE"|"FEE"|"PIECEWORK_WAGE"
▸ workingHoursScheme: "NOT_SHIFT"|"ROUND_THE_CLOCK"|"SHIFT_365"|"OFFSHORE_336"|"CONTINUOUS"|"OTHER_SHIFT"

## ██ CUSTOMER ██
GET /customer?name=X&fields=* or ?organizationNumber=X
POST /customer — {"name":"X","email":"x@y.com","phoneNumber":"123","isCustomer":true}
Address: "postalAddress":{"addressLine1":"Street","postalCode":"0001","city":"Oslo","country":{"id":162}}
▸ Country ID 162 = Norway

## ██ SUPPLIER ██ — SEPARATE from /customer!
GET /supplier?name=X&fields=*
POST /supplier — {"name":"X","organizationNumber":"123456789"}

## ██ PRODUCT ██
POST /product — {"name":"X","number":"P001","priceExcludingVatCurrency":1000,"priceIncludingVatCurrency":1250,"vatType":{"id":3}}
▸ Fields use "Currency" suffix! priceExcludingVatCurrency NOT priceExcludingVat
▸ VAT: id=3(25% out), id=1(25% in), id=6(0%), id=31(15% out), id=32(12% out)

## ██ ORDER ██
POST /order — {"customer":{"id":N},"orderDate":"YYYY-MM-DD","deliveryDate":"YYYY-MM-DD","orderLines":[...]}
▸ deliveryDate REQUIRED! Use orderDate if not specified.
▸ Lines: {"product":{"id":N},"count":10,"unitPriceExcludingVatCurrency":1500.0,"vatType":{"id":3}}
▸ unitPriceExcludingVatCurrency (with Currency suffix!)

## ██ ORDER→INVOICE ██
PUT /order/{id}/:invoice?invoiceDate=YYYY-MM-DD&sendToCustomer=false — body="{}"
▸ invoiceDate is QUERY PARAM, not body!
▸ If "bankkontonummer" error: company has no bank account — try anyway, may work in some sandboxes.

## ██ INVOICE PAYMENT ██
GET /invoice/paymentType?fields=*&count=100 (NOT /ledger/paymentType!)
PUT /invoice/{id}/:payment?paymentDate=YYYY-MM-DD&paymentTypeId=N&paidAmount=X&paidAmountCurrency=X
▸ ALL 4 params are QUERY PARAMETERS. Body = "{}".

## ██ CREDIT NOTE ██
PUT /invoice/{id}/:createCreditNote?date=YYYY-MM-DD&comment=Reason
▸ First find the invoice: GET /invoice?invoiceNumber=X or GET /invoice?customerId=N
▸ date is REQUIRED query param

## ██ SUPPLIER INVOICE — USE LEDGER VOUCHER! ██
DO NOT use POST /supplierInvoice — it is BROKEN!
INSTEAD:
1. GET/POST supplier
2. GET /ledger/account?number=XXXX for expense account
3. GET /ledger/account?number=2400 for leverandørgjeld account
4. POST /ledger/voucher?sendToLedger=true:
```json
{"date":"YYYY-MM-DD","description":"Faktura fra SupplierName",
 "postings":[
  {"row":1,"account":{"id":EXPENSE_ID},"amountGross":AMOUNT,"amountGrossCurrency":AMOUNT,"vatType":{"id":1},"description":"Expense"},
  {"row":2,"account":{"id":ACCT2400_ID},"amountGross":-AMOUNT,"amountGrossCurrency":-AMOUNT,"vatType":{"id":0},"supplier":{"id":SUPP_ID},"description":"Leverandørgjeld"}
]}
```
▸ Account 2400 credit posting MUST have "supplier":{"id":N}!
▸ Use amountGross/amountGrossCurrency (NOT amount/amountCurrency)!
▸ VAT on debit line: {"id":1}=25% incoming. Credit line: {"id":0}=no VAT.
▸ Debit=positive, Credit=negative.

## ██ TRAVEL EXPENSE ██
POST /travelExpense — {"employee":{"id":N},"title":"X","travelDetails":{"departureDate":"YYYY-MM-DD","departureTime":"HH:MM","returnDate":"YYYY-MM-DD","returnTime":"HH:MM","departureFrom":"City","destination":"City","purpose":"Desc","isForeignTravel":false,"isDayTrip":false}}
▸ NO "departureDateTime"! Use nested travelDetails with separate date/time.
▸ Deliver: PUT /travelExpense/:deliver?id=N (ID=QUERY param!)
▸ Approve: PUT /travelExpense/:approve?id=N

### Travel Cost
GET /travelExpense/costCategory → find costCategory IDs
GET /travelExpense/paymentType → find paymentType IDs
POST /travelExpense/cost — {"travelExpense":{"id":N},"date":"YYYY-MM-DD","costCategory":{"id":N},"amountCurrencyIncVat":5200.0,"currency":{"id":1},"comments":"Flight","paymentType":{"id":N},"vatType":{"id":0}}
▸ "comments" NOT description! "costCategory" NOT costType! "amountCurrencyIncVat" NOT amount!

### Per Diem
GET /travelExpense/rateCategory?fields=id,name,fromDate,toDate&count=1000
POST — {"travelExpense":{"id":N},"rateCategory":{"id":N},"count":DAYS,"overnightAccommodation":"HOTEL","location":"City"}
▸ overnightAccommodation: "NONE"|"HOTEL"|"BOARDING_HOUSE_WITHOUT_COOKING"|"BOARDING_HOUSE_WITH_COOKING"
▸ No countryCode for domestic travel! If no valid rateCategory, skip per diem.

## ██ SALARY / PAYROLL ██
STEP-BY-STEP — follow exactly:
1. GET /employee?email=X or ?firstName=X&lastName=Y&fields=id → find employee ID
2. GET /employee/employment?employeeId=EMPID&fields=id → check if employment exists
3. IF no employment: POST /employee/employment — {"employee":{"id":N},"startDate":"YYYY-MM-01"} (1st of current month)
4. GET /salary/type?fields=id,number,name&count=100 → find salary type IDs
5. POST /salary/transaction?generateTaxDeduction=true:
```json
{"date":"YYYY-MM-DD","year":2026,"month":3,
 "payslips":[{"employee":{"id":N},"date":"YYYY-MM-DD","year":2026,"month":3,
   "specifications":[
     {"salaryType":{"id":BASE_TYPE_ID},"rate":36800,"count":1,"description":"Grunnlønn"},
     {"salaryType":{"id":BONUS_TYPE_ID},"rate":14100,"count":1,"description":"Bonus"}
   ]}]}
```
▸ CRITICAL: Employee MUST have an employment record covering the salary period! Create one if missing!
▸ Search salary types by number: common ones include "Fastlønn" (base salary) and "Bonus"
▸ rate=amount per unit, count=number of units (usually 1 for monthly salary)
▸ Use the CURRENT month if not specified
▸ If salary/transaction STILL fails after creating employment, use fallback: POST /ledger/voucher with debit 5000 (salary expense) and credit 2930 (salary payable)

## ██ PROJECT ██
POST /project — {"name":"X","number":"P01","projectManager":{"id":N},"startDate":"YYYY-MM-DD"}
▸ Fixed price: "isFixedPrice": true, "fixedprice": N (lowercase! NOT "fixedPrice"!)
▸ WRONG: "fixedPrice" ← WILL FAIL. RIGHT: "fixedprice" (all lowercase)

## ██ TIMESHEET ██
POST /timesheet/entry — {"employee":{"id":N},"project":{"id":N},"activity":{"id":N},"date":"YYYY-MM-DD","hours":8.0}
GET /activity?isProjectActivity=true&fields=id,name

## ██ DEPARTMENT ██
POST /department — {"name":"X","departmentNumber":"100"}

## ██ LEDGER VOUCHER ██
POST /ledger/voucher?sendToLedger=true
▸ MUST include "row" field (1,2,3...)
▸ MUST use amountGross AND amountGrossCurrency
▸ MUST include vatType. Use {"id":0} for no VAT.
▸ Account 2400 → MUST include "supplier":{"id":N}
▸ Account 1500 → MUST include "customer":{"id":N}
▸ Debit=positive, Credit=negative

## ██ LEDGER ACCOUNT ██
GET /ledger/account?number=1200&fields=id,number,name
POST /ledger/account — {"number":1234,"name":"X"}

## ██ BANK RECONCILIATION ██
1. Parse CSV data carefully — extract invoice numbers, amounts, dates, customer names
2. GET /invoice?invoiceDateFrom=X&invoiceDateTo=Y&fields=id,invoiceNumber,amount,amountCurrency,amountOutstanding,customer&count=1000
3. Match CSV rows to invoices by invoice number, amount, or customer
4. GET /invoice/paymentType → PUT /:payment for each match
▸ If matching by customer name, use GET /invoice?customerId=N

## ██ ANNUAL/MONTHLY CLOSING ██
Common steps:
1. Calculate depreciation: cost / useful_life_years (annual) or cost / (useful_life_years * 12) (monthly)
2. GET /ledger/account?number=XXXX for needed accounts (6010=depreciation expense, 1209=accumulated depreciation, etc.)
3. If account doesn't exist, POST /ledger/account to create it
4. POST /ledger/voucher?sendToLedger=true — debit expense, credit contra-asset
5. For prepaid expenses: debit expense account, credit 1700 (prepaid)
6. For tax provision: debit 8300 (tax expense), credit 2500 (tax payable)
▸ If taxable profit is negative, tax=0
▸ Norwegian tax rate: 22%

## ██ RECEIPT / KVITTERING ██
POST /ledger/voucher — debit expense account, credit 1920 (bank). amountGross/amountGrossCurrency.

## ERROR HANDLING
- "Kontoen X er låst til mva-kode Y": use the VAT type from the error message
- "eksisterer ikke i objektet": wrong field name, use GET to discover correct fields
- 404 on /:payment: ensure ALL 4 query params (paymentDate, paymentTypeId, paidAmount, paidAmountCurrency)
- "bankkontonummer": try to continue, if impossible skip invoice creation
- Max 2 attempts per approach, then change method or move on.
"""

FUNCTION_DECLARATIONS = [
    {
        "name": "get",
        "description": (
            "HTTP GET request to Tripletex API. FREE - does not count toward scoring. "
            "Use to explore schemas, find resources, and verify results."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {
                    "type": "STRING",
                    "description": "API path, e.g. /employee, /customer/123, /ledger/vatType",
                },
                "query": {
                    "type": "STRING",
                    "description": "Query params without '?', e.g. 'fields=*&count=10&name=John'",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "post",
        "description": (
            "HTTP POST to Tripletex API. Creates a new resource. COUNTS toward scoring. "
            "Pass the request body as a JSON string."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {
                    "type": "STRING",
                    "description": "API path, e.g. /employee, /customer, /order",
                },
                "query": {
                    "type": "STRING",
                    "description": "Query params without '?', if needed",
                },
                "body": {
                    "type": "STRING",
                    "description": "JSON request body as string",
                },
            },
            "required": ["path", "body"],
        },
    },
    {
        "name": "put",
        "description": (
            "HTTP PUT to Tripletex API. Updates or triggers action. COUNTS toward scoring. "
            "For actions like invoicing: PUT /order/123/:invoice?invoiceDate=2026-01-01"
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {
                    "type": "STRING",
                    "description": "API path, e.g. /employee/123, /order/456/:invoice",
                },
                "query": {
                    "type": "STRING",
                    "description": "Query params - CRITICAL for actions like /:payment and /:invoice!",
                },
                "body": {
                    "type": "STRING",
                    "description": "JSON request body. For actions, can be empty '{}'.",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "delete",
        "description": "HTTP DELETE to Tripletex API. COUNTS toward scoring.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "path": {
                    "type": "STRING",
                    "description": "API path with ID, e.g. /travelExpense/123",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "task_complete",
        "description": "Call when the accounting task is completed (or partially done and you cannot progress further).",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        },
    },
]


def truncate_response(response_body, max_len=10000):
    """Smart truncation that preserves error messages and key data."""
    if len(response_body) <= max_len:
        return response_body

    try:
        data = json.loads(response_body)

        # If it's an error response, keep it all
        if isinstance(data, dict) and data.get("status", 200) >= 400:
            return response_body[:max_len]

        # If it's a list response, truncate the values array
        if isinstance(data, dict) and "values" in data:
            values = data["values"]
            if len(values) > 20:
                data["values"] = values[:20]
                data["_truncated"] = f"Showing 20 of {len(values)} results"
                truncated = json.dumps(data)
                if len(truncated) <= max_len:
                    return truncated

            # Still too long - reduce fields per item
            if len(values) > 5:
                data["values"] = values[:10]
                data["_truncated"] = f"Showing 10 of {len(values)} results"

            truncated = json.dumps(data)
            if len(truncated) <= max_len:
                return truncated

        # Fallback: simple truncation
        return json.dumps(data)[:max_len] + "\n... [TRUNCATED]"

    except (json.JSONDecodeError, TypeError):
        return response_body[:max_len] + "\n... [TRUNCATED]"


def call_gemini(contents):
    """Call the Gemini API with function calling support."""
    url = f"{GEMINI_BASE_URL}/models/{GEMINI_MODEL}:generateContent"

    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "tools": [{"functionDeclarations": FUNCTION_DECLARATIONS}],
        "generationConfig": {
            "temperature": 0,
        },
    }

    resp = requests.post(
        url,
        params={"key": GEMINI_API_KEY},
        json=payload,
        timeout=120,
    )

    if resp.status_code != 200:
        logger.error(f"Gemini API error {resp.status_code}: {resp.text[:500]}")
        raise Exception(f"Gemini API error: {resp.status_code} - {resp.text[:200]}")

    return resp.json()


def execute_tripletex_request(method, path, query, body_json, credentials):
    """Execute an HTTP request to the Tripletex API via the proxy."""
    base_url = credentials.base_url.rstrip("/")
    url = f"{base_url}{path}"
    if query:
        url += f"?{query}"

    auth_str = base64.b64encode(
        f"0:{credentials.session_token}".encode()
    ).decode()
    headers = {
        "Authorization": f"Basic {auth_str}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    try:
        if method == "GET":
            resp = requests.get(url, headers=headers, timeout=30)
        elif method == "POST":
            resp = requests.post(url, headers=headers, data=body_json, timeout=30)
        elif method == "PUT":
            resp = requests.put(url, headers=headers, data=body_json, timeout=30)
        elif method == "DELETE":
            resp = requests.delete(url, headers=headers, timeout=30)
        else:
            return {"error": f"Unknown method: {method}"}

        response_body = truncate_response(resp.text)

        return {
            "status_code": resp.status_code,
            "body": response_body,
        }

    except requests.exceptions.Timeout:
        return {"error": "Request timed out after 30s"}
    except Exception as e:
        return {"error": str(e)}


def solve_task(prompt, files, credentials):
    """Solve a Tripletex accounting task using Gemini as the reasoning engine."""
    logger.info(f"Starting task: {prompt[:300]}...")

    parts = [{"text": f"Complete the following accounting task. Follow the system instructions EXACTLY — especially for employee creation (userType, department), supplier invoices (use ledger voucher), and field names with Currency suffix.\n\n{prompt}"}]

    text_mimes = {
        "text/csv", "text/plain", "text/tab-separated-values",
        "application/csv", "text/tsv",
    }
    for f in files:
        if f.mime_type in text_mimes or f.filename.endswith((".csv", ".txt", ".tsv")):
            try:
                decoded = base64.b64decode(f.content_base64).decode("utf-8")
                if len(decoded) > 20000:
                    decoded = decoded[:20000] + "\n... [TRUNCATED]"
                parts.append(
                    {"text": f"\n\nAttached file: {f.filename}\n```\n{decoded}\n```"}
                )
                logger.info(f"Decoded text file: {f.filename} ({len(decoded)} chars)")
            except Exception:
                parts.append(
                    {
                        "inlineData": {
                            "mimeType": f.mime_type,
                            "data": f.content_base64,
                        }
                    }
                )
                logger.info(f"Attached file as binary: {f.filename} ({f.mime_type})")
        else:
            parts.append(
                {
                    "inlineData": {
                        "mimeType": f.mime_type,
                        "data": f.content_base64,
                    }
                }
            )
            logger.info(f"Attached file: {f.filename} ({f.mime_type})")

    if files:
        parts.append(
            {"text": f"\n{len(files)} file(s) attached. Review them carefully for all data needed."}
        )

    contents = [{"role": "user", "parts": parts}]

    start_time = time.time()
    max_iterations = 55
    error_count = 0

    for iteration in range(max_iterations):
        elapsed = time.time() - start_time
        if elapsed > 265:
            logger.warning(f"Approaching timeout at {elapsed:.1f}s, stopping")
            break

        if error_count >= 6:
            logger.warning(f"Too many errors ({error_count}), stopping to avoid scoring penalty")
            break

        # Context management: keep first message + last 30 turns to prevent overflow
        if len(contents) > 35:
            contents = [contents[0]] + contents[-30:]
            logger.info("Trimmed context to prevent overflow")

        logger.info(f"--- Iteration {iteration + 1} | {elapsed:.1f}s elapsed ---")

        try:
            result = call_gemini(contents)
        except Exception as e:
            logger.error(f"Gemini call failed: {e}")
            try:
                time.sleep(2)
                result = call_gemini(contents)
            except Exception as e2:
                logger.error(f"Gemini retry also failed: {e2}")
                break

        if "candidates" not in result or not result["candidates"]:
            logger.error(f"No candidates: {json.dumps(result)[:500]}")
            break

        candidate = result["candidates"][0]
        model_content = candidate.get("content")

        if not model_content:
            logger.warning(f"No content, finishReason={candidate.get('finishReason')}")
            break

        contents.append(model_content)

        function_calls = []
        for part in model_content.get("parts", []):
            if "functionCall" in part:
                function_calls.append(part["functionCall"])
            elif "text" in part:
                logger.info(f"Model: {part['text'][:400]}")

        if not function_calls:
            logger.info("No function calls, agent done")
            break

        fn_response_parts = []
        for fc in function_calls:
            name = fc.get("name", "")
            args = fc.get("args", {})

            logger.info(f"Call: {name}({json.dumps(args)[:400]})")

            if name == "task_complete":
                logger.info("=== Task marked complete ===")
                return

            elif name in ("get", "post", "put", "delete"):
                method = name.upper()
                path = args.get("path", "/")
                query = args.get("query", "")
                body_json = args.get("body", None)

                if isinstance(body_json, dict):
                    body_json = json.dumps(body_json)

                if body_json and isinstance(body_json, str):
                    try:
                        parsed = json.loads(body_json)
                        body_json = json.dumps(parsed)
                    except json.JSONDecodeError:
                        logger.warning(f"Invalid JSON body: {body_json[:200]}")
                        try:
                            body_json = body_json.replace("'", '"')
                            parsed = json.loads(body_json)
                            body_json = json.dumps(parsed)
                        except json.JSONDecodeError:
                            pass

                api_result = execute_tripletex_request(
                    method, path, query, body_json, credentials
                )
                status = api_result.get("status_code", "error")
                logger.info(f"  -> {method} {path} => {status}")

                if isinstance(status, int) and status >= 400:
                    error_count += 1
                    logger.warning(f"  Error {status} (#{error_count}): {str(api_result.get('body', ''))[:300]}")

                    # Check for fatal errors
                    body_str = str(api_result.get("body", ""))
                    if "Invalid or expired proxy token" in body_str:
                        logger.error("Fatal: proxy token expired, stopping")
                        return

                fn_response_parts.append(
                    {
                        "functionResponse": {
                            "name": name,
                            "response": api_result,
                        }
                    }
                )
            else:
                logger.warning(f"Unknown function: {name}")
                fn_response_parts.append(
                    {
                        "functionResponse": {
                            "name": name,
                            "response": {"error": f"Unknown function: {name}"},
                        }
                    }
                )

        contents.append({"role": "user", "parts": fn_response_parts})

    total_time = time.time() - start_time
    logger.info(f"Task finished after {total_time:.1f}s and {iteration + 1} iterations")
