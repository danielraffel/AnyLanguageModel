#!/usr/bin/env python3
"""
Manual test for claude_sdk_wrapper with tools support.
This test demonstrates the wrapper can:
1. Register tools
2. Receive tool invocations from Claude
3. Send tool results back
"""

import asyncio
import json
import sys
from asyncio.subprocess import Process


async def test_wrapper_with_tools():
    """Test the wrapper with a simple draw_pixel tool"""

    # Start the wrapper subprocess
    process = await asyncio.create_subprocess_exec(
        sys.executable, "claude_sdk_wrapper.py",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    print("✓ Started wrapper subprocess")

    async def send_command(cmd):
        """Send a command to the wrapper"""
        cmd_json = json.dumps(cmd) + "\n"
        process.stdin.write(cmd_json.encode())
        await process.stdin.drain()
        print(f"→ Sent: {cmd['command']}")

    async def read_response():
        """Read one response line"""
        line = await process.stdout.readline()
        if line:
            response = json.loads(line.decode().strip())
            print(f"← Received: {response.get('type')} - {response.get('command', response.get('message_type', 'data'))}")
            return response
        return None

    try:
        # 1. Create client with draw_pixel tool
        print("\n1. Creating client with draw_pixel tool...")
        await send_command({
            "command": "create_client",
            "params": {
                "tools": [{
                    "name": "draw_pixel",
                    "description": "Draw a single pixel on canvas",
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "x": {"type": "integer", "description": "X coordinate"},
                            "y": {"type": "integer", "description": "Y coordinate"},
                            "color": {"type": "string", "description": "Hex color"}
                        },
                        "required": ["x", "y", "color"]
                    }
                }]
            }
        })

        # Read create_client response
        response = await read_response()
        if response.get("type") == "response" and response.get("success"):
            print(f"✓ Client created with {response.get('tools_registered')} tool(s)")
            print(f"  Model: {response.get('model')}")
        else:
            print(f"✗ Failed to create client: {response}")
            return False

        # 2. Send a query that should trigger tool use
        print("\n2. Sending query to draw a red pixel...")
        await send_command({
            "command": "query",
            "params": {
                "prompt": "Draw a red pixel at coordinates (10, 20) using the draw_pixel tool."
            }
        })

        # Read query acknowledgment
        response = await read_response()
        if response.get("type") == "response" and response.get("command") == "query":
            print("✓ Query sent")

        # 3. Wait for messages (tool invocation or text)
        print("\n3. Waiting for Claude's response...")
        tool_invocation = None
        max_messages = 20  # Limit messages to prevent infinite loop
        message_count = 0

        while message_count < max_messages:
            response = await asyncio.wait_for(read_response(), timeout=30.0)
            if not response:
                break

            message_count += 1

            if response.get("type") == "tool_invocation":
                tool_invocation = response
                print(f"✓ Tool invocation received!")
                print(f"  Tool: {tool_invocation.get('name')}")
                print(f"  ID: {tool_invocation.get('tool_use_id')}")
                print(f"  Input: {tool_invocation.get('input')}")

                # 4. Send tool result back
                print("\n4. Sending tool result...")
                await send_command({
                    "command": "tool_result",
                    "params": {
                        "tool_use_id": tool_invocation.get("tool_use_id"),
                        "content": "Drew red pixel at (10, 20)",
                        "is_error": False
                    }
                })

                # Read tool_result acknowledgment
                result_ack = await read_response()
                if result_ack.get("type") == "response":
                    print("✓ Tool result sent")

            elif response.get("type") == "message":
                # Check for ResultMessage which indicates completion
                if response.get("message_type") == "ResultMessage":
                    print("✓ Received ResultMessage - conversation complete")
                    break
                elif response.get("message_type") == "AssistantMessage":
                    content = response.get("content", [])
                    for block in content:
                        if block.get("type") == "text":
                            print(f"  Claude: {block.get('text')}")

        # 5. Disconnect
        print("\n5. Disconnecting...")
        await send_command({"command": "disconnect", "params": {}})
        response = await read_response()
        if response and response.get("type") == "response":
            print("✓ Disconnected")

        # Summary
        print("\n" + "="*60)
        if tool_invocation:
            print("✅ SUCCESS: Tool invocation flow worked!")
            print(f"   - Tool registered: draw_pixel")
            print(f"   - Tool called by Claude: {tool_invocation.get('name')}")
            print(f"   - Tool result sent back successfully")
        else:
            print("⚠️  WARNING: No tool invocation detected")
            print("   Claude may have responded without using the tool")

        return tool_invocation is not None

    except asyncio.TimeoutError:
        print("✗ Timeout waiting for response")
        return False
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        # Cleanup
        if process.stdin:
            process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), timeout=2.0)
        except asyncio.TimeoutError:
            process.kill()


if __name__ == "__main__":
    print("="*60)
    print("Testing Claude SDK Wrapper with Tools Support")
    print("="*60)
    result = asyncio.run(test_wrapper_with_tools())
    sys.exit(0 if result else 1)
