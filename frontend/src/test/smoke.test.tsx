import { render, screen } from "@testing-library/react"

it("renders smoke div", () => {
  render(<div>smoke</div>)
  expect(screen.getByText("smoke")).toBeInTheDocument()
})
