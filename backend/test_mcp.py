import asyncio
from mcp_server import scrape_github, analyze_profile, generate_card_html, save_card

async def main():
    try:
        print("1. Calling scrape_github('torvalds')...")
        github_data = await scrape_github("torvalds")
        print(f"Scraped data for: {github_data.get('name')}")
        
        print("2. Calling analyze_profile...")
        analysis = await analyze_profile(github_data)
        
        print("3. Calling generate_card_html...")
        html = await generate_card_html("torvalds", github_data, analysis)
        print(f"Generated HTML length: {len(html)} characters")
        
        print("\n--- Final Output ---")
        print(f"Card Theme: {analysis.get('card_theme')}")
        print(f"Developer Vibe: {analysis.get('developer_vibe')}")
        
    except Exception as e:
        print(f"FAILED: {e}")

if __name__ == "__main__":
    asyncio.run(main())
