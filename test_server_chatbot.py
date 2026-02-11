#!/usr/bin/env python3
"""
Test script for Azure SQL MCP Server with Azure OpenAI Chat

This script tests the MCP server functionality and provides
an interactive chat interface using Azure OpenAI GPT-4o.
"""

import os
import sys
import json
from dotenv import load_dotenv
from openai import AzureOpenAI

# Load environment variables
load_dotenv()

# Import the server module
sys.path.insert(0, os.path.dirname(__file__))
import azure_sql_mcp

# Initialize Azure OpenAI client
client = AzureOpenAI(
    api_key=os.getenv("AZURE_OPENAI_API_KEY"),
    api_version="2024-02-15-preview",
    azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT")
)

# Chat history (last 10 conversations)
chat_history = []
MAX_HISTORY = 10

def get_available_tools():
    """Get list of available database tools."""
    return [
        {
            "type": "function",
            "function": {
                "name": "execute_sql_query",
                "description": "Execute a SQL query on the Azure SQL database. Use for SELECT, INSERT, UPDATE, DELETE.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "SQL query to execute (e.g., 'SELECT * FROM customers WHERE city = ?')"
                        },
                        "params": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Optional query parameters for parameterized queries"
                        }
                    },
                    "required": ["query"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "list_tables",
                "description": "List all tables in the database or get info about a specific table.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "table_name": {
                            "type": "string",
                            "description": "Optional: specific table name to get info about"
                        }
                    }
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "get_table_schema",
                "description": "Get detailed schema information for a specific table including columns, data types, and constraints.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "table_name": {
                            "type": "string",
                            "description": "Name of the table to get schema for"
                        }
                    },
                    "required": ["table_name"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "get_table_data",
                "description": "Retrieve data from a specific table with pagination support.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "table_name": {
                            "type": "string",
                            "description": "Name of the table to retrieve data from"
                        },
                        "limit": {
                            "type": "integer",
                            "description": "Maximum number of rows to return (default: 100)",
                            "default": 100
                        },
                        "offset": {
                            "type": "integer",
                            "description": "Number of rows to skip for pagination (default: 0)",
                            "default": 0
                        }
                    },
                    "required": ["table_name"]
                }
            }
        }
    ]

def execute_tool(tool_name, arguments):
    """Execute a database tool and return results."""
    try:
        if tool_name == "execute_sql_query":
            query = arguments.get("query")
            params = arguments.get("params")
            params_tuple = tuple(params) if params else None
            results = azure_sql_mcp.execute_query(query, params_tuple)
            return json.dumps(results, default=str)
        
        elif tool_name == "list_tables":
            table_name = arguments.get("table_name")
            if table_name:
                query = """
                    SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE
                    FROM INFORMATION_SCHEMA.TABLES
                    WHERE TABLE_NAME = ?
                """
                results = azure_sql_mcp.execute_query(query, (table_name,))
            else:
                query = """
                    SELECT TABLE_SCHEMA, TABLE_NAME, TABLE_TYPE
                    FROM INFORMATION_SCHEMA.TABLES
                    WHERE TABLE_TYPE = 'BASE TABLE'
                    ORDER BY TABLE_NAME
                """
                results = azure_sql_mcp.execute_query(query)
            return json.dumps({"tables": results}, default=str)
        
        elif tool_name == "get_table_schema":
            table_name = arguments.get("table_name")
            query = """
                SELECT 
                    COLUMN_NAME, DATA_TYPE, IS_NULLABLE, 
                    CHARACTER_MAXIMUM_LENGTH, COLUMN_DEFAULT
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_NAME = ?
                ORDER BY ORDINAL_POSITION
            """
            results = azure_sql_mcp.execute_query(query, (table_name,))
            return json.dumps({"table_name": table_name, "columns": results}, default=str)
        
        elif tool_name == "get_table_data":
            table_name = arguments.get("table_name")
            limit = arguments.get("limit", 100)
            offset = arguments.get("offset", 0)
            query = f"""
                SELECT * FROM [{table_name}]
                ORDER BY (SELECT NULL)
                OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
            """
            results = azure_sql_mcp.execute_query(query, (offset, limit))
            return json.dumps({"rows": results, "count": len(results)}, default=str)
        
        else:
            return json.dumps({"error": f"Unknown tool: {tool_name}"})
    
    except Exception as e:
        return json.dumps({"error": str(e)})

def chat_with_database(user_message):
    """Chat with the database using Azure OpenAI."""
    global chat_history
    
    # Add user message to history
    chat_history.append({"role": "user", "content": user_message})
    
    # Keep only last 10 conversations (20 messages)
    if len(chat_history) > MAX_HISTORY * 2:
        chat_history = chat_history[-(MAX_HISTORY * 2):]
    
    # System prompt
    system_message = {
        "role": "system",
        "content": """You are a helpful database assistant with access to an Azure SQL database. 
You can help users query data, explore tables, and analyze information.

When users ask questions:
1. Use list_tables to explore available tables
2. Use get_table_schema to understand table structure
3. Use execute_sql_query to run SQL queries
4. Use get_table_data to retrieve table contents

Always explain what you're doing and present results in a clear, readable format.
For complex queries, break them down into steps."""
    }
    
    messages = [system_message] + chat_history
    
    # Initial API call
    response = client.chat.completions.create(
        model=os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o"),
        messages=messages,
        tools=get_available_tools(),
        tool_choice="auto",
        temperature=0.7,
        max_tokens=2000
    )
    
    assistant_message = response.choices[0].message
    
    # Handle tool calls
    while assistant_message.tool_calls:
        chat_history.append(assistant_message)
        
        # Execute all tool calls
        for tool_call in assistant_message.tool_calls:
            tool_name = tool_call.function.name
            arguments = json.loads(tool_call.function.arguments)
            
            print(f"\n🔧 Calling tool: {tool_name}")
            print(f"   Arguments: {json.dumps(arguments, indent=2)}")
            
            result = execute_tool(tool_name, arguments)
            
            # Add tool result to messages
            chat_history.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": result
            })
        
        # Get next response
        messages = [system_message] + chat_history
        response = client.chat.completions.create(
            model=os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o"),
            messages=messages,
            tools=get_available_tools(),
            tool_choice="auto",
            temperature=0.7,
            max_tokens=2000
        )
        
        assistant_message = response.choices[0].message
    
    # Add final assistant response to history
    chat_history.append(assistant_message)
    
    return assistant_message.content

def interactive_chat():
    """Run interactive chat session."""
    print("\n" + "=" * 60)
    print("Azure SQL Database Chat Assistant (Powered by GPT-4o)")
    print("=" * 60)
    print("\nCommands:")
    print("  - Type your question to chat with the database")
    print("  - Type 'history' to see conversation history")
    print("  - Type 'clear' to clear history")
    print("  - Type 'exit' or 'quit' to exit")
    print("\nExamples:")
    print("  - 'What tables are in the database?'")
    print("  - 'Show me the schema of the customers table'")
    print("  - 'How many records are in the orders table?'")
    print("  - 'Find customers from Seattle'")
    print("=" * 60 + "\n")
    
    while True:
        try:
            user_input = input("\n💬 You: ").strip()
            
            if not user_input:
                continue
            
            if user_input.lower() in ['exit', 'quit', 'q']:
                print("\n👋 Goodbye!")
                break
            
            if user_input.lower() == 'clear':
                chat_history.clear()
                print("\n✓ Chat history cleared")
                continue
            
            if user_input.lower() == 'history':
                print("\n📜 Chat History:")
                for i, msg in enumerate(chat_history):
                    role = msg.get('role', 'unknown')
                    if role == 'user':
                        print(f"\n  [{i+1}] You: {msg['content']}")
                    elif role == 'assistant':
                        print(f"  [{i+1}] Assistant: {msg.get('content', '[Tool call]')}")
                continue
            
            # Get response
            print("\n🤖 Assistant: ", end="", flush=True)
            response = chat_with_database(user_input)
            print(response)
            
        except KeyboardInterrupt:
            print("\n\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")

def main():
    """Run tests and start chat."""
    print("=" * 60)
    print("Azure SQL MCP Server - Interactive Chat")
    print("=" * 60)
    
    # Check environment variables
    print("\nChecking configuration...")
    required_vars = [
        "AZURE_SQL_SERVER",
        "AZURE_SQL_DATABASE", 
        "AZURE_SQL_USERNAME",
        "AZURE_SQL_PASSWORD",
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_DEPLOYMENT_NAME"
    ]
    
    missing_vars = []
    for var in required_vars:
        value = os.getenv(var)
        if not value:
            missing_vars.append(var)
            print(f"✗ {var}: NOT SET")
        else:
            if "PASSWORD" in var or "KEY" in var:
                display_value = "*" * 8
            else:
                display_value = value
            print(f"✓ {var}: {display_value}")
    
    if missing_vars:
        print(f"\n✗ Missing: {', '.join(missing_vars)}")
        print("\nAdd to your .env file:")
        print("AZURE_OPENAI_API_KEY=your-key")
        print("AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/")
        print("AZURE_OPENAI_DEPLOYMENT_NAME=gpt-4o")
        return False
    
    # Test database connection
    print("\nTesting database connection...")
    try:
        azure_sql_mcp.get_db_connection()
        print("✓ Database connected")
    except Exception as e:
        print(f"✗ Database connection failed: {e}")
        return False
    
    # Start interactive chat
    interactive_chat()
    
    return True

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)